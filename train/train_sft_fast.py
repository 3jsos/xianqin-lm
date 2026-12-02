"""Fast manual SFT loop (4-bit LoRA) on the 文言 task set.

Mirrors train_sft.py but avoids Trainer overhead; used because Trainer measured
~5x slower on this 8 GB card.

python train/train_sft_fast.py --init-adapter out/wenyan-cpt/adapter
"""

from __future__ import annotations

import argparse
import json
import math
import random
import time
from pathlib import Path

import torch
import torch.nn.functional as F
from peft import PeftModel
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model-path", default="data/models/Qwen3.5-2B")
    ap.add_argument("--init-adapter", default="out/wenyan-cpt/adapter")
    ap.add_argument("--data", default="data/clean/sft.jsonl")
    ap.add_argument("--out", default="out/wenyan-sft")
    ap.add_argument("--seq-len", type=int, default=320)
    ap.add_argument("--accum", type=int, default=4)
    ap.add_argument("--lr", type=float, default=5e-5)
    ap.add_argument("--epochs", type=float, default=1.0)
    ap.add_argument("--max-steps", type=int, default=0)
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    torch.manual_seed(42)
    torch.backends.cuda.matmul.allow_tf32 = True
    out_dir = ROOT / args.out
    out_dir.mkdir(parents=True, exist_ok=True)

    mid = str(ROOT / args.model_path)
    tok = AutoTokenizer.from_pretrained(mid, trust_remote_code=True)
    if tok.pad_token is None:
        tok.pad_token = tok.eos_token
    eos = tok.eos_token or ""

    rows = [json.loads(l) for l in (ROOT / args.data).read_text(encoding="utf-8").splitlines() if l.strip()]
    if args.limit:
        rows = rows[: args.limit]
    print(f"sft rows {len(rows):,}", flush=True)

    encoded = []
    for r in rows:
        m = r["messages"]
        try:
            prompt = tok.apply_chat_template(m[:-1], tokenize=False, add_generation_prompt=True,
                                             enable_thinking=False)
        except TypeError:
            prompt = tok.apply_chat_template(m[:-1], tokenize=False, add_generation_prompt=True)
        p = tok(prompt, add_special_tokens=False)["input_ids"]
        a = tok(m[-1]["content"] + eos, add_special_tokens=False)["input_ids"]
        ids = (p + a)[: args.seq_len]
        labels = ([-100] * len(p) + a)[: args.seq_len]
        if sum(1 for x in labels if x != -100) >= 4:
            encoded.append((ids, labels))
    print(f"usable {len(encoded):,} rows", flush=True)

    quant = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4",
                               bnb_4bit_use_double_quant=True,
                               bnb_4bit_compute_dtype=torch.bfloat16)
    model = AutoModelForCausalLM.from_pretrained(
        mid, quantization_config=quant, device_map={"": 0},
        attn_implementation="sdpa", trust_remote_code=True)
    model.config.use_cache = False
    adapter = ROOT / args.init_adapter
    if adapter.exists():
        print("loading adapter", adapter, flush=True)
        model = PeftModel.from_pretrained(model, str(adapter), is_trainable=True)
    model.train()

    params = [p for p in model.parameters() if p.requires_grad]
    opt = torch.optim.AdamW(params, lr=args.lr, betas=(0.9, 0.95), weight_decay=0.01)
    total_steps = args.max_steps or int(len(encoded) / args.accum * args.epochs)
    warmup = max(10, int(total_steps * 0.03))

    def lr_at(step: int) -> float:
        if step < warmup:
            return args.lr * (step + 1) / warmup
        p = (step - warmup) / max(1, total_steps - warmup)
        return args.lr * 0.5 * (1 + math.cos(math.pi * min(1.0, p)))

    step = 0
    t0 = time.time()
    running = 0.0
    torch.cuda.reset_peak_memory_stats()
    idx = list(range(len(encoded)))
    for epoch in range(int(math.ceil(args.epochs))):
        random.shuffle(idx)
        for j, k in enumerate(idx):
            ids, labels = encoded[k]
            x = torch.tensor([ids], device="cuda")
            y = torch.tensor([labels], device="cuda")
            logits = model(input_ids=x).logits[:, :-1]
            loss = F.cross_entropy(logits.reshape(-1, logits.size(-1)),
                                   y[:, 1:].reshape(-1), ignore_index=-100)
            (loss / args.accum).backward()
            running += loss.item()
            if (j + 1) % args.accum == 0:
                torch.nn.utils.clip_grad_norm_(params, 1.0)
                for g in opt.param_groups:
                    g["lr"] = lr_at(step)
                opt.step()
                opt.zero_grad(set_to_none=True)
                step += 1
                if step % 20 == 0:
                    el = time.time() - t0
                    print(f"step {step}/{total_steps} loss {running/20:.4f} "
                          f"lr {lr_at(step):.2e} {step*args.accum*250/el:.0f} tok/s "
                          f"mem {torch.cuda.max_memory_allocated()/1e9:.1f}GB", flush=True)
                    running = 0.0
                if args.max_steps and step >= args.max_steps:
                    break
        if args.max_steps and step >= args.max_steps:
            break

    model.save_pretrained(out_dir / "adapter")
    tok.save_pretrained(out_dir / "tokenizer")
    (out_dir / "train_meta.json").write_text(json.dumps({
        "stage": "sft", "rows": len(encoded), "steps": step, "lr": args.lr,
        "minutes": round((time.time() - t0) / 60, 1), "init_adapter": str(adapter),
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print("saved", out_dir / "adapter", "in", round((time.time() - t0) / 60, 1), "min", flush=True)


if __name__ == "__main__":
    main()
