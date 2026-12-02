"""Load Qwen3.5-2B, report memory, run a LoRA training step benchmark."""

import time

import torch
from peft import LoraConfig, get_peft_model
from transformers import AutoModelForCausalLM, AutoTokenizer

MID = r"C:\Users\JasonH\Documents\deepseek-harness\default-workspace\xianqin-lm\data\models\Qwen3.5-2B"
TARGETS = ["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"]

t0 = time.time()
tok = AutoTokenizer.from_pretrained(MID, trust_remote_code=True)
model = AutoModelForCausalLM.from_pretrained(
    MID, torch_dtype=torch.bfloat16, device_map={"": 0},
    attn_implementation="sdpa", trust_remote_code=True)
print("class", type(model).__name__, "params", sum(p.numel() for p in model.parameters()) / 1e9, "B", flush=True)
print("loaded in", round(time.time() - t0), "s; mem", round(torch.cuda.memory_allocated() / 1e9, 2), "GB", flush=True)
print("has vision:", hasattr(model, "visual") or hasattr(getattr(model, "model", None), "visual"), flush=True)

model.config.use_cache = False
model.gradient_checkpointing_enable()
model = get_peft_model(model, LoraConfig(
    r=32, lora_alpha=64, lora_dropout=0.05, bias="none",
    task_type="CAUSAL_LM", target_modules=TARGETS))
model.print_trainable_parameters()

ids = torch.randint(0, 1000, (1, 512), device="cuda")
opt = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=1e-4)
loss = model(input_ids=ids, labels=ids).loss
loss.backward(); opt.step(); opt.zero_grad(set_to_none=True)
torch.cuda.synchronize()
print("warmup mem", round(torch.cuda.max_memory_allocated() / 1e9, 2), "GB", flush=True)
t1 = time.time()
for i in range(3):
    loss = model(input_ids=ids, labels=ids).loss
    loss.backward(); opt.step(); opt.zero_grad(set_to_none=True)
torch.cuda.synchronize()
dt = (time.time() - t1) / 3
print(f"RESULT {dt:.2f}s/step {512/dt:.0f} tok/s peak {torch.cuda.max_memory_allocated()/1e9:.2f}GB", flush=True)
