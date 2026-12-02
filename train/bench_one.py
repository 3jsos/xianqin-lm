"""Benchmark a single configuration, unbuffered, one config per process.

python train/bench_one.py qlora 1024 2
"""

import sys
import time

import torch
from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

MID = r"C:\Users\JasonH\Documents\deepseek-harness\default-workspace\xianqin-lm\data\models\Qwen2.5-1.5B-Instruct"
TARGETS = ["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"]

mode = sys.argv[1] if len(sys.argv) > 1 else "qlora"
seq = int(sys.argv[2]) if len(sys.argv) > 2 else 1024
batch = int(sys.argv[3]) if len(sys.argv) > 3 else 2

torch.cuda.reset_peak_memory_stats()
t0 = time.time()
tok = AutoTokenizer.from_pretrained(MID)
quant = None
dtype = torch.bfloat16
if mode == "qlora":
    quant = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4",
                               bnb_4bit_use_double_quant=True,
                               bnb_4bit_compute_dtype=torch.bfloat16)
    dtype = None
model = AutoModelForCausalLM.from_pretrained(MID, quantization_config=quant, torch_dtype=dtype,
                                             device_map={"": 0}, attn_implementation="sdpa")
model.config.use_cache = False
if quant:
    model = prepare_model_for_kbit_training(model, use_gradient_checkpointing=True)
else:
    model.gradient_checkpointing_enable()
model = get_peft_model(model, LoraConfig(r=32, lora_alpha=64, lora_dropout=0.05, bias="none",
                                         task_type="CAUSAL_LM", target_modules=TARGETS))
print(f"loaded in {time.time()-t0:.0f}s", flush=True)

ids = torch.randint(0, 1000, (batch, seq), device="cuda")
opt = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=1e-4)
loss = model(input_ids=ids, labels=ids).loss
loss.backward(); opt.step(); opt.zero_grad(set_to_none=True)
torch.cuda.synchronize()
print("warmup done", flush=True)

t1 = time.time()
for i in range(3):
    loss = model(input_ids=ids, labels=ids).loss
    loss.backward(); opt.step(); opt.zero_grad(set_to_none=True)
    print(f"step {i} loss={loss.item():.3f}", flush=True)
torch.cuda.synchronize()
dt = (time.time() - t1) / 3
print(f"RESULT {mode} seq={seq} batch={batch} {dt:.2f}s/step {batch*seq/dt:.0f} tok/s "
      f"peak={torch.cuda.max_memory_allocated()/1e9:.2f}GB", flush=True)
