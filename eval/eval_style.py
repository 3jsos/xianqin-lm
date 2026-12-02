"""Quantitative evaluation: held-out perplexity + style metrics.

Metrics
-------
ppl          : perplexity on held-out books (never seen in CPT)
classical    : density of pre-Qin function words per 1k chars
modern       : density of modern particles per 1k chars (higher = more 白话)
sent_len     : mean characters between 。！？
distinct2    : distinct character-bigram ratio (diversity)
corpus_cov   : share of generated char bigrams that occur in the corpus

python eval/eval_style.py --adapter out/sft-lora/adapter --samples reports/samples.json
"""

from __future__ import annotations

import argparse
import json
import math
import re
from collections import Counter
from pathlib import Path

import torch
from peft import PeftModel
from transformers import AutoModelForCausalLM, AutoTokenizer

ROOT = Path(__file__).resolve().parents[1]
CLEAN = ROOT / "data" / "clean"
CLASSICAL_FW = set("之乎者也矣焉哉兮耳夫盖故是以其所")
MODERN_PART = re.compile(r"[的了呢吧吗啊嘛呀]")


def load_val_texts() -> list[str]:
    splits = json.loads((CLEAN / "splits.json").read_text(encoding="utf-8"))
    wanted = set(splits["val"])
    out = []
    for line in (CLEAN / "passages.jsonl").read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        if r["book"] in wanted and r.get("cpt", True):
            out.append(r["text"])
    return out


def build_bigram_set(texts: list[str]) -> set[str]:
    s = set()
    for t in texts:
        for i in range(len(t) - 1):
            s.add(t[i:i + 2])
    return s


def style_metrics(text: str, corpus_bigrams: set[str]) -> dict:
    chars = [c for c in text if "\u4e00" <= c <= "\u9fff"]
    n = max(1, len(chars))
    sents = [s for s in re.split(r"[。！？；]", text) if s.strip()]
    bigrams = [text[i:i + 2] for i in range(len(text) - 1)]
    d2 = len(set(bigrams)) / max(1, len(bigrams))
    cov = sum(1 for b in bigrams if b in corpus_bigrams) / max(1, len(bigrams))
    return {
        "chars": len(chars),
        "classical_per_1k": round(sum(1 for c in chars if c in CLASSICAL_FW) / n * 1000, 1),
        "modern_per_1k": round(len(MODERN_PART.findall(text)) / n * 1000, 1),
        "sent_len": round(n / max(1, len(sents)), 1),
        "distinct2": round(d2, 3),
        "corpus_cov": round(cov, 3),
    }


def perplexity(model, tok, texts: list[str], seq_len: int = 1024, max_blocks: int = 60) -> float:
    ids, sep = [], tok("\n", add_special_tokens=False)["input_ids"]
    for t in texts:
        ids += tok(t, add_special_tokens=False)["input_ids"] + sep
    blocks = [ids[i:i + seq_len] for i in range(0, len(ids), seq_len) if len(ids[i:i + seq_len]) == seq_len]
    blocks = blocks[:max_blocks]
    losses = []
    with torch.no_grad():
        for b in blocks:
            x = torch.tensor([b], device=model.device)
            out = model(input_ids=x, labels=x)
            losses.append(out.loss.item())
    return round(math.exp(sum(losses) / len(losses)), 2)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model-path", default="data/models/Qwen3.5-2B")
    ap.add_argument("--adapter", default="")
    ap.add_argument("--samples", default="reports/samples.json")
    ap.add_argument("--label", default="model")
    ap.add_argument("--ppl", action="store_true", help="also compute held-out perplexity")
    ap.add_argument("--out", default="reports/eval.json")
    args = ap.parse_args()

    val = load_val_texts()
    corpus_bigrams = build_bigram_set(val)
    print(f"val passages {len(val):,}")

    result = {"label": args.label, "adapter": args.adapter, "val_passages": len(val)}
    samples = json.loads((ROOT / args.samples).read_text(encoding="utf-8"))
    per_task = []
    for s in samples:
        m = style_metrics(s["output"], corpus_bigrams)
        m["task"] = s["task"]
        m["sample"] = s["output"][:80]
        per_task.append(m)
    result["samples"] = per_task
    for task in sorted({s["task"] for s in per_task}):
        rows = [r for r in per_task if r["task"] == task]
        result[f"agg_{task}"] = {
            k: round(sum(r[k] for r in rows) / len(rows), 2)
            for k in ("chars", "classical_per_1k", "modern_per_1k", "sent_len", "distinct2", "corpus_cov")
        }

    if args.ppl:
        mp = ROOT / args.model_path
        model_id = str(mp) if mp.exists() else args.model_path
        tok = AutoTokenizer.from_pretrained(model_id, trust_remote_code=True)
        model = AutoModelForCausalLM.from_pretrained(
            model_id, torch_dtype=torch.bfloat16, device_map={"": 0}, trust_remote_code=True)
        if args.adapter:
            model = PeftModel.from_pretrained(model, str(ROOT / args.adapter))
        model.eval()
        result["ppl"] = perplexity(model, tok, val)
        print("ppl", result["ppl"])

    out = ROOT / args.out
    prev = json.loads(out.read_text(encoding="utf-8")) if out.exists() else []
    if isinstance(prev, dict):
        prev = [prev]
    prev = [p for p in prev if p.get("label") != args.label] + [result]
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(prev, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2)[:1200])


if __name__ == "__main__":
    main()
