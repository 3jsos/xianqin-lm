"""Continued pre-training (LoRA / QLoRA) on the pre-Qin & Han corpus.

The corpus is packed into fixed-length blocks so every token is trained on;
loss is computed over the whole block (standard causal LM objective).

Examples
--------
python train/train_cpt.py --model Qwen/Qwen2.5-1.5B-Instruct --epochs 1
python train/train_cpt.py --smoke            # 30 steps, checks the pipeline
"""

from __future__ import annotations

import argparse
import json
import math
import os
import random
import sys
import time
from pathlib import Path

import torch
from datasets import Dataset
from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
from transformers import (
    AutoModelForCausalLM,
    AutoTokenizer,
    BitsAndBytesConfig,
    Trainer,
    TrainingArguments,
    default_data_collator,
    set_seed,
)

ROOT = Path(__file__).resolve().parents[1]
CLEAN = ROOT / "data" / "clean"


def load_corpus(splits: dict, which: str) -> list[dict]:
    wanted = set(splits[which])
    rows = []
    with (CLEAN / "passages.jsonl").open(encoding="utf-8") as fh:
        for line in fh:
            r = json.loads(line)
            if r["book"] in wanted and r.get("cpt", True):
                rows.append(r)
    return rows


def weighted_texts(rows: list[dict], tok, budget_tokens: int, seed: int = 42) -> list[str]:
    """Sample passages so each era contributes in proportion to weight x size."""
    rng = random.Random(seed)
    by_era: dict[str, list[dict]] = {}
    for r in rows:
        by_era.setdefault(r.get("era", "秦汉"), []).append(r)
    total_w = sum(r["chars"] * r.get("era_weight", 1.0) for r in rows)
    target_chars = int(budget_tokens * 1.15)
    out: list[str] = []
    for era, items in by_era.items():
        share = sum(r["chars"] * r.get("era_weight", 1.0) for r in items) / total_w
        need = int(target_chars * share)
        got = 0
        # cap repeats so a tiny archaic set is emphasised but not memorised
        max_rep = 8 if era in ("西周", "春秋") else 3
        reps = {id(r): 0 for r in items}
        while got < need:
            r = rng.choice(items)
            if reps[id(r)] >= max_rep:
                if all(reps[id(x)] >= max_rep for x in items):
                    break
                continue
            reps[id(r)] += 1
            out.append(r["text"])
            got += r["chars"]
        print(f"  era {era}: {got:,} chars (target {need:,})", flush=True)
    rng.shuffle(out)
    return out


def pack_blocks(tokenizer, texts: list[str], seq_len: int) -> dict:
    """Concatenate passages with a separator, then cut into seq_len blocks."""
    ids: list[int] = []
    sep = tokenizer("\n", add_special_tokens=False)["input_ids"]
    eos = tokenizer.eos_token_id
    for t in texts:
        ids.extend(tokenizer(t, add_special_tokens=False)["input_ids"])
        ids.extend(sep)
        if eos is not None:
            ids.append(eos)
    n = len(ids) // seq_len
    blocks = [ids[i * seq_len:(i + 1) * seq_len] for i in range(n)]
    print(f"packed {len(ids):,} tokens -> {len(blocks):,} blocks of {seq_len}")
    return {"input_ids": blocks, "labels": [b[:] for b in blocks]}


class CausalTrainer(Trainer):
    """Manual cross-entropy so the logged loss is per-token, not accumulation-scaled."""

    def compute_loss(self, model, inputs, return_outputs=False, **kwargs):
        labels = inputs.pop("labels")
        out = model(**inputs)
        # causal shift: logits[t] predicts labels[t+1]; keep bf16 to save memory
        logits = out.logits[:, :-1]
        target = labels[:, 1:]
        loss = torch.nn.functional.cross_entropy(
            logits.reshape(-1, logits.size(-1)), target.reshape(-1), ignore_index=-100)
        if os.environ.get("DEBUG_LOSS"):
            print(f"CL loss={loss.item():.4f} logits_max={out.logits.max().item():.2f} "
                  f"target_max={target.max().item()} target_min={target.min().item()}", flush=True)
        inputs["labels"] = labels
        return (loss, out) if return_outputs else loss


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="Qwen/Qwen2.5-1.5B-Instruct")
    ap.add_argument("--model-path", default="data/models/Qwen2.5-1.5B-Instruct")
    ap.add_argument("--seq-len", type=int, default=512)
    ap.add_argument("--epochs", type=float, default=1.0)
    ap.add_argument("--batch", type=int, default=1)
    ap.add_argument("--grad-accum", type=int, default=16)
    ap.add_argument("--lr", type=float, default=2e-4)
    ap.add_argument("--lora-r", type=int, default=64)
    ap.add_argument("--lora-alpha", type=int, default=128)
    ap.add_argument("--max-steps", type=int, default=-1)
    ap.add_argument("--token-budget", type=int, default=6_000_000,
                    help="weighted sampling budget in tokens")
    ap.add_argument("--no-weighted", action="store_true")
    ap.add_argument("--max-books", type=int, default=0, help="limit corpus books (debug)")
    ap.add_argument("--no-4bit", action="store_true")
    ap.add_argument("--out", default="out/cpt-lora")
    ap.add_argument("--smoke", action="store_true")
    ap.add_argument("--resume", default="")
    args = ap.parse_args()

    set_seed(42)
    out_dir = ROOT / args.out
    out_dir.mkdir(parents=True, exist_ok=True)

    splits = json.loads((CLEAN / "splits.json").read_text(encoding="utf-8"))
    train_rows = load_corpus(splits, "train")
    val_rows = load_corpus(splits, "val")
    val_texts = [r["text"] for r in val_rows]
    if args.max_books:
        train_rows = train_rows[: args.max_books * 200]
        val_texts = val_texts[:400]
    print(f"train passages {len(train_rows):,}  val passages {len(val_texts):,}")

    local = ROOT / args.model_path
    model_id = str(local) if local.exists() else args.model
    print("base model:", model_id)
    tok = AutoTokenizer.from_pretrained(model_id, trust_remote_code=True)
    if tok.pad_token is None:
        tok.pad_token = tok.eos_token

    if args.no_weighted:
        train_texts = [r["text"] for r in train_rows]
        print(f"unweighted: {len(train_texts):,} passages")
    else:
        print("weighted sampling by era:")
        train_texts = weighted_texts(train_rows, tok, args.token_budget)
        print(f"weighted stream: {len(train_texts):,} passages")
    quant = None
    if not args.no_4bit:
        quant = BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_quant_type="nf4",
            bnb_4bit_use_double_quant=True,
            bnb_4bit_compute_dtype=torch.bfloat16,
        )
    model = AutoModelForCausalLM.from_pretrained(
        model_id,
        quantization_config=quant,
        torch_dtype=torch.bfloat16 if quant is None else None,
        device_map={"": 0},
        attn_implementation="sdpa",
        trust_remote_code=True,
    )
    model.config.use_cache = False
    if quant is not None:
        model = prepare_model_for_kbit_training(model, use_gradient_checkpointing=True)
    else:
        model.gradient_checkpointing_enable()

    targets = ["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"]
    lora = LoraConfig(
        r=args.lora_r, lora_alpha=args.lora_alpha, lora_dropout=0.05,
        bias="none", task_type="CAUSAL_LM", target_modules=targets,
    )
    model = get_peft_model(model, lora)
    model.print_trainable_parameters()

    train_ds = Dataset.from_dict(pack_blocks(tok, train_texts, args.seq_len))
    val_dict = pack_blocks(tok, val_texts, args.seq_len)
    for k in val_dict:
        val_dict[k] = val_dict[k][:64]  # keep evaluation cheap on an 8 GB card
    val_ds = Dataset.from_dict(val_dict)

    steps_per_epoch = max(1, math.ceil(len(train_ds) / (args.batch * args.grad_accum)))
    total_steps = args.max_steps if args.max_steps > 0 else int(steps_per_epoch * args.epochs)
    warmup = max(5, int(total_steps * 0.03))
    targs = TrainingArguments(
        output_dir=str(out_dir),
        per_device_train_batch_size=args.batch,
        per_device_eval_batch_size=2,
        gradient_accumulation_steps=args.grad_accum,
        num_train_epochs=args.epochs if args.max_steps < 0 else 1,
        max_steps=args.max_steps if args.max_steps > 0 else -1,
        learning_rate=args.lr,
        lr_scheduler_type="cosine",
        warmup_steps=warmup,
        logging_steps=10,
        save_steps=max(100, total_steps // 3) if total_steps > 300 else 50,
        save_total_limit=2,
        eval_strategy="no",
        bf16=True,
        gradient_checkpointing=False,
        optim="adamw_torch",
        report_to=[],
        dataloader_num_workers=0,
        remove_unused_columns=False,
        ddp_find_unused_parameters=False,
        logging_first_step=True,
        seed=42,
    )
    trainer = CausalTrainer(
        model=model, args=targs,
        train_dataset=train_ds, eval_dataset=val_ds,
        data_collator=default_data_collator,
    )
    t0 = time.time()
    trainer.train(resume_from_checkpoint=args.resume or None)
    print(f"train finished in {(time.time()-t0)/60:.1f} min")
    model.save_pretrained(out_dir / "adapter")
    tok.save_pretrained(out_dir / "tokenizer")
    meta = {
        "base_model": args.model, "stage": "cpt", "seq_len": args.seq_len,
        "epochs": args.epochs, "lr": args.lr, "lora_r": args.lora_r,
        "train_tokens": len(train_ds) * args.seq_len,
        "books": len(splits["train"]),
    }
    (out_dir / "train_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print("saved adapter to", out_dir / "adapter")


if __name__ == "__main__":
    main()
