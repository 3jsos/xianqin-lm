import json
from pathlib import Path

import torch
from peft import LoraConfig, get_peft_model
from transformers import AutoModelForCausalLM, AutoTokenizer

ROOT = Path(__file__).resolve().parents[1]
MID = str(ROOT / "data/models/Qwen2.5-1.5B-Instruct")
tok = AutoTokenizer.from_pretrained(MID)

rows = [json.loads(l) for l in (ROOT / "data/clean/passages.jsonl").read_text(encoding="utf-8").splitlines()]
splits = json.loads((ROOT / "data/clean/splits.json").read_text(encoding="utf-8"))
train = set(splits["train"])
texts = [r["text"] for r in rows if r["book"] in train and r.get("cpt", True)]
print("passages", len(texts), "first:", texts[0][:60])

ids = []
sep = tok("\n", add_special_tokens=False)["input_ids"]
for t in texts[:2000]:
    ids += tok(t, add_special_tokens=False)["input_ids"] + sep
print("tokens", len(ids), "max id", max(ids), "vocab", len(tok))
blocks = [ids[i:i + 512] for i in range(0, len(ids) - 512, 512)][:4]
print("decode block0:", repr(tok.decode(blocks[0])[:120]))

model = AutoModelForCausalLM.from_pretrained(MID, torch_dtype=torch.bfloat16, device_map={"": 0})
model.config.use_cache = False
model.gradient_checkpointing_enable()
model = get_peft_model(model, LoraConfig(r=64, lora_alpha=128, lora_dropout=0.05,
                                         target_modules=["q_proj", "k_proj", "v_proj", "o_proj",
                                                         "gate_proj", "up_proj", "down_proj"],
                                         task_type="CAUSAL_LM"))
opt = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=2e-4)
for step, b in enumerate(blocks):
    x = torch.tensor([b], device="cuda")
    out = model(input_ids=x, labels=x)
    out.loss.backward()
    opt.step(); opt.zero_grad(set_to_none=True)
    print(f"step {step} loss {out.loss.item():.3f}", flush=True)
