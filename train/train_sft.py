"""Instruction tuning (LoRA) on the four task families built by build_sft.py.

Starts from the CPT adapter when one is supplied, so the run is a genuine
two-stage recipe: learn the grammar on raw pre-Qin/Han prose, then learn the
task formats.

python train/train_sft.py --init-adapter out/cpt-lora/adapter --epochs 1
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

import torch
from datasets import Dataset
from peft import LoraConfig, PeftModel, get_peft_model, prepare_model_for_kbit_training
from transformers import (
    AutoModelForCausalLM,
    AutoTokenizer,
    BitsAndBytesConfig,
    Trainer,
    TrainingArguments,
    set_seed,
)

ROOT = Path(__file__).resolve().parents[1]
CLEAN = ROOT / "data" / "clean"


class SFTCollator:
    def __init__(self, pad_id: int):
        self.pad_id = pad_id

    def __call__(self, features):
        width = max(len(f["input_ids"]) for f in features)
        input_ids, labels, attn = [], [], []
        for f in features:
            pad = width - len(f["input_ids"])
            input_ids.append(f["input_ids"] + [self.pad_id] * pad)
            labels.append(f["labels"] + [-100] * pad)
            attn.append([1] * len(f["input_ids"]) + [0] * pad)
        return {
            "input_ids": torch.tensor(input_ids, dtype=torch.long),
            "labels": torch.tensor(labels, dtype=torch.long),
            "attention_mask": torch.tensor(attn, dtype=torch.long),
        }


class SFTTrainer(Trainer):
    """Per-token cross-entropy so logs are comparable across accumulation sizes."""

    def compute_loss(self, model, inputs, return_outputs=False, **kwargs):
        labels = inputs.pop("labels")
        out = model(**inputs)
        # keep logits in bf16: a float32 copy of 512x151k blows past 8 GB
        logits = out.logits[:, :-1]
        target = labels[:, 1:]
        loss = torch.nn.functional.cross_entropy(
            logits.reshape(-1, logits.size(-1)), target.reshape(-1), ignore_index=-100)
        inputs["labels"] = labels
        return (loss, out) if return_outputs else loss


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="Qwen/Qwen3.5-2B")
    ap.add_argument("--model-path", default="data/models/Qwen3.5-2B")
    ap.add_argument("--init-adapter", default="out/wenyan-cpt/adapter")
    ap.add_argument("--data", default="data/clean/sft.jsonl")
    ap.add_argument("--seq-len", type=int, default=1024)
    ap.add_argument("--epochs", type=float, default=1.0)
    ap.add_argument("--batch", type=int, default=2)
    ap.add_argument("--grad-accum", type=int, default=8)
    ap.add_argument("--lr", type=float, default=5e-5)
    ap.add_argument("--lora-r", type=int, default=32)
    ap.add_argument("--lora-alpha", type=int, default=64)
    ap.add_argument("--max-steps", type=int, default=-1)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--out", default="out/wenyan-sft")
    args = ap.parse_args()

    set_seed(42)
    out_dir = ROOT / args.out
    out_dir.mkdir(parents=True, exist_ok=True)
    model_id = str(ROOT / args.model_path) if (ROOT / args.model_path).exists() else args.model

    tok = AutoTokenizer.from_pretrained(model_id, trust_remote_code=True)
    if tok.pad_token is None:
        tok.pad_token = tok.eos_token
    eos = tok.eos_token or ""

    rows = [json.loads(l) for l in (ROOT / args.data).read_text(encoding="utf-8").splitlines() if l.strip()]
    if args.limit:
        rows = rows[: args.limit]
    print(f"sft rows: {len(rows):,}")

    def encode(row):
        msgs = row["messages"]
        try:
            prompt = tok.apply_chat_template(msgs[:-1], tokenize=False, add_generation_prompt=True,
                                             enable_thinking=False)
        except TypeError:
            prompt = tok.apply_chat_template(msgs[:-1], tokenize=False, add_generation_prompt=True)
        answer = msgs[-1]["content"] + eos
        p_ids = tok(prompt, add_special_tokens=False)["input_ids"]
        a_ids = tok(answer, add_special_tokens=False)["input_ids"]
        ids = (p_ids + a_ids)[: args.seq_len]
        labels = ([-100] * len(p_ids) + a_ids)[: args.seq_len]
        return {"input_ids": ids, "labels": labels}

    ds = Dataset.from_list([encode(r) for r in rows])

    model = AutoModelForCausalLM.from_pretrained(
        model_id, torch_dtype=torch.bfloat16, device_map={"": 0},
        attn_implementation="sdpa", trust_remote_code=True,
    )
    model.config.use_cache = False
    model.gradient_checkpointing_enable()

    adapter_path = ROOT / args.init_adapter
    if adapter_path.exists():
        print("loading CPT adapter:", adapter_path)
        model = PeftModel.from_pretrained(model, str(adapter_path), is_trainable=True)
    else:
        lora = LoraConfig(
            r=args.lora_r, lora_alpha=args.lora_alpha, lora_dropout=0.05, bias="none",
            task_type="CAUSAL_LM",
            target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
        )
        model = get_peft_model(model, lora)
    model.print_trainable_parameters()

    steps = args.max_steps if args.max_steps > 0 else int(len(ds) / (args.batch * args.grad_accum) * args.epochs)
    targs = TrainingArguments(
        output_dir=str(out_dir),
        per_device_train_batch_size=args.batch,
        gradient_accumulation_steps=args.grad_accum,
        num_train_epochs=args.epochs if args.max_steps < 0 else 1,
        max_steps=args.max_steps if args.max_steps > 0 else -1,
        learning_rate=args.lr,
        lr_scheduler_type="cosine",
        warmup_steps=max(5, int(steps * 0.03)),
        logging_steps=10,
        save_steps=max(100, steps // 3),
        save_total_limit=2,
        bf16=True,
        gradient_checkpointing=True,
        gradient_checkpointing_kwargs={"use_reentrant": False},
        optim="paged_adamw_8bit",
        report_to=[],
        dataloader_num_workers=0,
        remove_unused_columns=False,
        seed=42,
    )
    trainer = SFTTrainer(
        model=model, args=targs, train_dataset=ds,
        data_collator=SFTCollator(tok.pad_token_id),
    )
    trainer.train()
    model.save_pretrained(out_dir / "adapter")
    tok.save_pretrained(out_dir / "tokenizer")
    (out_dir / "train_meta.json").write_text(json.dumps({
        "base_model": args.model, "stage": "sft", "rows": len(rows),
        "epochs": args.epochs, "lr": args.lr, "init_adapter": str(adapter_path),
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print("saved", out_dir / "adapter")


if __name__ == "__main__":
    main()

