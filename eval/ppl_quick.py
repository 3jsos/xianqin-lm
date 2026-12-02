"""Quick same-tokenizer perplexity: Qwen3.5 base vs + adapter, 8 blocks of 512."""

import json
import math
from pathlib import Path

import torch
from peft import PeftModel
from transformers import AutoModelForCausalLM, AutoTokenizer

ROOT = Path(__file__).resolve().parents[1]
MID = str(ROOT / "data/models/Qwen3.5-2B")
tok = AutoTokenizer.from_pretrained(MID, trust_remote_code=True)
splits = json.loads((ROOT / "data/clean/splits.json").read_text(encoding="utf-8"))
val = set(splits["val"])
texts = [json.loads(l)["text"] for l in (ROOT / "data/clean/passages.jsonl").read_text(encoding="utf-8").splitlines()
         if json.loads(l)["book"] in val]
ids = []
for t in texts:
    ids += tok(t, add_special_tokens=False)["input_ids"] + tok("\n", add_special_tokens=False)["input_ids"]
blocks = [ids[i:i + 512] for i in range(0, len(ids) - 512, 512)][:8]


def ppl(model) -> float:
    losses = []
    for b in blocks:
        x = torch.tensor([b], device="cuda")
        with torch.no_grad():
            losses.append(model(input_ids=x, labels=x).loss.item())
    return round(math.exp(sum(losses) / len(losses)), 2)


model = AutoModelForCausalLM.from_pretrained(
    MID, torch_dtype=torch.bfloat16, device_map={"": 0}, attn_implementation="sdpa",
    trust_remote_code=True).eval()
base = ppl(model)
print("base ppl", base, flush=True)
model = PeftModel.from_pretrained(model, str(ROOT / "out/wenyan-sft/adapter")).eval()
sft = ppl(model)
print("sft ppl", sft, flush=True)
(ROOT / "reports/ppl_v2.json").write_text(json.dumps({"base": base, "sft": sft, "blocks": len(blocks),
                                                      "seq": 512}, ensure_ascii=False, indent=2),
                                         encoding="utf-8")
