"""Fast manual CPT loop for Qwen3.5-2B (4-bit LoRA).

transformers' Trainer is ~5x slower than the equivalent hand-written loop on
this card (measured), mostly from per-step Python/accelerator overhead, so the
long CPT run uses this loop instead.

python train/train_cpt_fast.py --token-budget 4500000 --seq-len 256
"""

from __future__ import annotations

import argparse
import json
import math
import os
import random
import time
from pathlib import Path

import torch
import torch.nn.functional as F
from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

ROOT = Path(__file__).resolve().parents[1]
CLEAN = ROOT / "data" / "clean"
TARGETS = ["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"]


def load_rows(which: str) -> list[dict]:
    splits = json.loads((CLEAN / "splits.json").read_text(encoding="utf-8"))
    wanted = set(splits[which])
    rows = []
    for line in (CLEAN / "passages.jsonl").read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        if r["book"] in wanted and r.get("cpt", True):
            rows.append(r)
    return rows


def weighted_stream(rows: list[dict], budget_tokens: int, seed: int = 42) -> list[str]:
    rng = random.Random(seed)
    by_era: dict[str, list[dict]] = {}
    for r in rows:
        by_era.setdefault(r["era"], []).append(r)
    total_w = sum(r["chars"] * r["era_weight"] for r in rows)
    target_chars = int(budget_tokens * 1.15)
    out: list[str] = []
    for era, items in by_era.items():
        share = sum(r["chars"] * r["era_weight"] for r in items) / total_w
        need = int(target_chars * share)
        cap = 10 if era in ("西周", "春秋") else 4
        reps = {id(r): 0 for r in items}
        got = 0
        guard = 0
        while got < need and guard < 2_000_000:
            guard += 1
            r = rng.choice(items)
            if reps[id(r)] >= cap:
                continue
            reps[id(r)] += 1
            out.append(r["text"])
            got += r["chars"]
        print(f"  {era}: {got:,}/{need:,} chars", flush=True)
    rng.shuffle(out)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model-path", default="data/models/Qwen3.5-2B")
    ap.add_argument("--out", default="out/wenyan-cpt")
    ap.add_argument("--token-budget", type=int, default=4_500_000)
    ap.add_argument("--seq-len", type=int, default=256)
    ap.add_argument("--accum", type=int, default=4)
    ap.add_argument("--lr", type=float, default=2e-4)
    ap.add_argument("--lora-r", type=int, default=64)
    ap.add_argument("--lora-alpha", type=int, default=128)
    ap.add_argument("--max-steps", type=int, default=0)
    args = ap.parse_args()

    torch.manual_seed(42)
    torch.backends.cuda.matmul.allow_tf32 = True
    out_dir = ROOT / args.out
    out_dir.mkdir(parents=True, exist_ok=True)

    mid = str(ROOT / args.model_path)
    tok = AutoTokenizer.from_pretrained(mid, trust_remote_code=True)
    if tok.pad_token is None:
        tok.pad_token = tok.eos_token

    rows = load_rows("train")
    print(f"passages {len(rows):,}", flush=True)
    texts = weighted_stream(rows, args.token_budget)

    ids: list[int] = []
    sep = tok("\n", add_special_tokens=False)["input_ids"]
    eos = tok.eos_token_id
    for t in texts:
        ids.extend(tok(t, add_special_tokens=False)["input_ids"])
        ids.extend(sep)
        if eos is not None:
            ids.append(eos)
    L = args.seq_len
    blocks = [ids[i:i + L] for i in range(0, len(ids) - L, L)]
    print(f"tokens {len(ids):,} blocks {len(blocks):,}", flush=True)

    quant = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4",
                               bnb_4bit_use_double_quant=True,
                               bnb_4bit_compute_dtype=torch.bfloat16)
    model = AutoModelForCausalLM.from_pretrained(
        mid, quantization_config=quant, device_map={"": 0},
        attn_implementation="sdpa", trust_remote_code=True)
    model.config.use_cache = False
    model = prepare_model_for_kbit_training(model, use_gradient_checkpointing=True)
    model = get_peft_model(model, LoraConfig(
        r=args.lora_r, lora_alpha=args.lora_alpha, lora_dropout=0.05, bias="none",
        task_type="CAUSAL_LM", target_modules=TARGETS))
    model.print_trainable_parameters()
    model.train()

    params = [p for p in model.parameters() if p.requires_grad]
    opt = torch.optim.AdamW(params, lr=args.lr, betas=(0.9, 0.95), weight_decay=0.01)
    steps_per_epoch = len(blocks) // args.accum
    total_steps = args.max_steps or steps_per_epoch
    warmup = max(10, int(total_steps * 0.02))

    def lr_at(step: int) -> float:
        if step < warmup:
            return args.lr * (step + 1) / warmup
        p = (step - warmup) / max(1, total_steps - warmup)
        return args.lr * 0.5 * (1 + math.cos(math.pi * min(1.0, p)))

    step = 0
    t0 = time.time()
    running = 0.0
    torch.cuda.reset_peak_memory_stats()
    order = list(range(len(blocks)))
    random.shuffle(order)
    for i, bi in enumerate(order):
        b = blocks[bi]
        x = torch.tensor([b], device="cuda")
        logits = model(input_ids=x).logits[:, :-1]
        loss = F.cross_entropy(logits.reshape(-1, logits.size(-1)),
                               x[:, 1:].reshape(-1), ignore_index=-100)
        (loss / args.accum).backward()
        running += loss.item()
        if os.environ.get("DEBUG_STEP") and i < 4:
            print("dbg", i, round(loss.item(), 3), "maxid", int(x.max()),
                  repr(tok.decode(x[0][:30])), flush=True)
        if (i + 1) % args.accum == 0:
            torch.nn.utils.clip_grad_norm_(params, 1.0)
            for g in opt.param_groups:
                g["lr"] = lr_at(step)
            opt.step()
            opt.zero_grad(set_to_none=True)
            step += 1
            if step % 20 == 0:
                el = time.time() - t0
                tps = (step * args.accum * args.seq_len) / el
                print(f"step {step}/{total_steps} loss {running/(20*args.accum):.4f} "
                      f"lr {lr_at(step):.2e} {tps:.0f} tok/s "
                      f"mem {torch.cuda.max_memory_allocated()/1e9:.1f}GB", flush=True)
                running = 0.0
            if args.max_steps and step >= args.max_steps:
                break
    model.save_pretrained(out_dir / "adapter")
    tok.save_pretrained(out_dir / "tokenizer")
    meta = {"base_model": args.model_path, "stage": "cpt", "seq_len": args.seq_len,
            "tokens": len(ids), "steps": step, "lr": args.lr, "lora_r": args.lora_r,
            "token_budget": args.token_budget, "minutes": round((time.time() - t0) / 60, 1)}
    (out_dir / "train_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print("saved", out_dir / "adapter", "in", meta["minutes"], "min", flush=True)


if __name__ == "__main__":
    main()
