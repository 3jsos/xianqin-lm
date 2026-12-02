"""Quick memory/speed probe for Qwen3.5-2B: 4-bit LoRA at a given seq length."""

import sys
import time

import torch
from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

MID = r"C:\Users\JasonH\Documents\deepseek-harness\default-workspace\xianqin-lm\data\models\Qwen3.5-2B"
TARGETS = ["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"]
seq = int(sys.argv[1]) if len(sys.argv) > 1 else 384
mode = sys.argv[2] if len(sys.argv) > 2 else "4bit"

tok = AutoTokenizer.from_pretrained(MID, trust_remote_code=True)
q = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4",
                       bnb_4bit_use_double_quant=True, bnb_4bit_compute_dtype=torch.bfloat16) if mode == "4bit" else None
t0 = time.time()
model = AutoModelForCausalLM.from_pretrained(
    MID, quantization_config=q,
    torch_dtype=torch.bfloat16 if q is None else None,
    device_map={"": 0}, attn_implementation="sdpa", trust_remote_code=True)
print("class", type(model).__name__, "params", round(sum(p.numel() for p in model.parameters()) / 1e9, 2), "B", flush=True)
print("load", round(time.time() - t0), "s mem", round(torch.cuda.memory_allocated() / 1e9, 2), "GB", flush=True)
model.config.use_cache = False
model = prepare_model_for_kbit_training(model, use_gradient_checkpointing=True) if q else model
if q is None:
    model.gradient_checkpointing_enable()
model = get_peft_model(model, LoraConfig(r=64, lora_alpha=128, lora_dropout=0.05, bias="none",
                                         task_type="CAUSAL_LM", target_modules=TARGETS))
ids = torch.randint(0, 1000, (1, seq), device="cuda")
opt = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=1e-4)
model(input_ids=ids, labels=ids).loss.backward()
opt.step(); opt.zero_grad(set_to_none=True); torch.cuda.synchronize()
print("warm peak", round(torch.cuda.max_memory_allocated() / 1e9, 2), "GB", flush=True)
t1 = time.time()
for _ in range(3):
    loss = model(input_ids=ids, labels=ids).loss
    loss.backward(); opt.step(); opt.zero_grad(set_to_none=True)
torch.cuda.synchronize()
dt = (time.time() - t1) / 3
print(f"RESULT {mode} seq={seq} {dt:.2f}s/step {seq/dt:.0f} tok/s peak {torch.cuda.max_memory_allocated()/1e9:.2f}GB", flush=True)
