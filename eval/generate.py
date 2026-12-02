"""Generate samples from the 文言 model (v2)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import torch
from peft import PeftModel
from transformers import AutoModelForCausalLM, AutoTokenizer

ROOT = Path(__file__).resolve().parents[1]

WENYAN_SYSTEM = (
    "你是先秦文言的作者。把用户的现代中文改写成先秦文言（雅言）："
    "以《论语》《孟子》的句法为骨，虚词各得其位，多用短句与对举；"
    "先举一喻或旧事，再落到眼前之事，末以判断或反问收住。"
    "不得用白话虚词（的了呢吧吗），不写成现代白话，不伪造经典出处，"
    "不加标题与 Markdown，篇幅约 100 到 180 字。"
)
PLAIN_SYSTEM = (
    "你是释礼官。把文言翻回清楚、短平的人话：第一句直接说意思，"
    "删去典故与比喻，保留原文的人称、对象、态度与诉求；"
    "不续写文言，不新增事实，不加标题与 Markdown。"
)
CLASSICAL_SYSTEM = (
    "你是先秦文言的作者。行文取法三代两汉：虚词各得其位，句读长短相间，"
    "叙事简而有节，议论质而有据。不作后世骈俪语，不用白话，不加解释。"
)

TASKS = [
    ("问礼", WENYAN_SYSTEM, "老板又让周末加班，我想拒绝"),
    ("问礼", WENYAN_SYSTEM, "朋友借钱不还，我该怎么温言相劝"),
    ("问礼", WENYAN_SYSTEM, "有人说会议纪要没人看，这句话怎么评价"),
    ("问礼", WENYAN_SYSTEM, "室友半夜打游戏开麦，我快疯了"),
    ("问礼", WENYAN_SYSTEM, "疯狂星期四，谁愿请我一食才合乎周礼"),
    ("释礼", PLAIN_SYSTEM, "吾聞古人設宴，非徒為口腹也，亦以觀朋友之義。今逢星期四，吾求一食於諸君，似為口饞，實以仁義相期。有願者，是以雞會友；無應者，亦不失禮，姑記此情而已。"),
    ("文言", CLASSICAL_SYSTEM, "以《尚书》的文法，作一段西周之文。"),
    ("文言", CLASSICAL_SYSTEM, "以《孟子》的文法，论义利之辨。"),
    ("文言", CLASSICAL_SYSTEM, "以《韩非子》的文法，论人主之术。"),
    ("文言", CLASSICAL_SYSTEM, "以《左传》的文法，记一次会盟。"),
]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model-path", default="data/models/Qwen3.5-2B")
    ap.add_argument("--adapter", default="")
    ap.add_argument("--out", default="reports/samples_v2.json")
    ap.add_argument("--max-new", type=int, default=360)
    ap.add_argument("--temp", type=float, default=0.85)
    ap.add_argument("--min-new", type=int, default=90)
    args = ap.parse_args()

    mp = ROOT / args.model_path
    model_id = str(mp) if mp.exists() else args.model_path
    tok = AutoTokenizer.from_pretrained(model_id, trust_remote_code=True)
    model = AutoModelForCausalLM.from_pretrained(
        model_id, torch_dtype=torch.bfloat16, device_map={"": 0},
        attn_implementation="sdpa", trust_remote_code=True)
    if args.adapter:
        model = PeftModel.from_pretrained(model, str(ROOT / args.adapter))
    model.eval()

    out = []
    for task, system, user in TASKS:
        msgs = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        try:
            prompt = tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True,
                                             enable_thinking=False)
        except TypeError:
            prompt = tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)
        ids = tok(prompt, return_tensors="pt").to(model.device)
        min_new = 0 if task == "释礼" else args.min_new
        with torch.no_grad():
            gen = model.generate(
                **ids, max_new_tokens=args.max_new, min_new_tokens=min_new,
                do_sample=True, temperature=args.temp, top_p=0.9, repetition_penalty=1.06,
                eos_token_id=[tok.convert_tokens_to_ids("<|im_end|>"), tok.eos_token_id],
                pad_token_id=tok.pad_token_id or tok.eos_token_id,
            )
        text = tok.decode(gen[0][ids["input_ids"].shape[1]:], skip_special_tokens=True).strip()
        out.append({"task": task, "user": user, "output": text})
        print(f"[{task}] {text[:50]}...", flush=True)
    (ROOT / args.out).parent.mkdir(parents=True, exist_ok=True)
    (ROOT / args.out).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print("saved", args.out)


if __name__ == "__main__":
    main()
