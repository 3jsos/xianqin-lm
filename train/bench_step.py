"""Micro-benchmark: 4-bit QLoRA vs bf16 LoRA step time on this GPU."""

import time

import torch
from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

MID = r"C:\Users\JasonH\Documents\deepseek-harness\default-workspace\xianqin-lm\data\models\Qwen2.5-1.5B-Instruct"
TARGETS = ["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"]


def bench(name, quant, dtype, seq, batch=2, steps=5):
    tok = AutoTokenizer.from_pretrained(MID)
    t0 = time.time()
    model = AutoModelForCausalLM.from_pretrained(
        MID, quantization_config=quant, torch_dtype=dtype,
        device_map={"": 0}, attn_implementation="sdpa")
    model.config.use_cache = False
    if quant:
        model = prepare_model_for_kbit_training(model, use_gradient_checkpointing=True)
    else:
        model.gradient_checkpointing_enable()
    model = get_peft_model(model, LoraConfig(
        r=32, lora_alpha=64, lora_dropout=0.05, bias="none",
        task_type="CAUSAL_LM", target_modules=TARGETS))
    opt = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=1e-4)
    ids = torch.randint(0, 1000, (batch, seq), device="cuda")
    # warmup
    out = model(input_ids=ids, labels=ids)
    out.loss.backward()
    opt.step(); opt.zero_grad(set_to_none=True)
    torch.cuda.synchronize()
    t1 = time.time()
    for _ in range(steps):
        out = model(input_ids=ids, labels=ids)
        out.loss.backward()
        opt.step(); opt.zero_grad(set_to_none=True)
    torch.cuda.synchronize()
    dt = (time.time() - t1) / steps
    print(f"{name:22s} seq={seq:<5} {dt:6.2f} s/step  {batch*seq/dt:8.0f} tok/s  "
          f"mem={torch.cuda.max_memory_allocated()/1e9:.2f}GB  load={time.time()-t0:.0f}s", flush=True)
    del model, opt
    torch.cuda.empty_cache(); torch.cuda.reset_peak_memory_stats()


q4 = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4",
                        bnb_4bit_use_double_quant=True, bnb_4bit_compute_dtype=torch.bfloat16)
bench("qlora-bf16", q4, None, 512)
bench("qlora-bf16", q4, None, 1024)
bench("lora-bf16", None, torch.bfloat16, 1024)
