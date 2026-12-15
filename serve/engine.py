"""Shared local-model engine for the API server and the web app."""

from __future__ import annotations

import gc
import re
import threading
from pathlib import Path

from lexicon import sanitize

import torch
from peft import PeftModel
from transformers import AutoModelForCausalLM, AutoTokenizer

ROOT = Path(__file__).resolve().parents[1]

_MD = re.compile(r"(\*\*|__|`|^#+\s*|^\s*[-*]\s+)", re.M)
_PREFIX = re.compile(r"^(改写|译文|周礼体|释义|回答|答)[:：]\s*")
_LATIN = re.compile(r"[A-Za-z][A-Za-z'’\- ]*")
_SPACE = re.compile(r"[ \t]{2,}")
_LEAD_QUOTES = "\"'“”‘’「」『』"
# the model likes to invent citations; the product forbids them
_CITE = re.compile(r"(《[^》]{1,14}》[^。！？]{0,6}(云|曰|说|言|有言|载)|"
                   r"(圣人|古人|孔子|周公|贤者|先王)(云|曰|说|言))")


def _drop_fake_citations(text: str) -> str:
    sents = re.split(r"(?<=[。！？])", text)
    kept = [s for s in sents
            if not _CITE.search(s)
            and "大周礼时代" not in s
            and not ("评论区" in s and "文案" in s)]
    out = "".join(kept).strip()
    # never let the filter eat most of the answer
    return out if len(out) >= max(60, len(text) * 0.55) else text


def clean_output(text: str) -> str:
    text = text.strip()
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
    text = sanitize(text)
    text = _MD.sub("", text)
    text = _PREFIX.sub("", text)
    # the 1.5B model occasionally drops English words mid-sentence
    text = _LATIN.sub("", text)
    text = _SPACE.sub(" ", text)
    text = re.sub(r"\s*([，。！？；：])\s*", r"\1", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    if len(text) > 2 and text[0] in _LEAD_QUOTES:
        text = text[1:].lstrip()
    if len(text) > 2 and text[-1] in _LEAD_QUOTES:
        text = text[:-1].rstrip()
    text = _drop_fake_citations(text)
    # cut a dangling fragment back to the last complete sentence
    if text and text[-1] not in "。！？…”’」』":
        cut = max(text.rfind("。"), text.rfind("！"), text.rfind("？"))
        if cut >= len(text) * 0.6:
            text = text[: cut + 1]
        else:
            text = text + "。"
    return text.strip()


class Engine:
    def __init__(self, model_path: str, adapter: str):
        self.model_path = model_path
        self.adapter = adapter
        self.lock = threading.Lock()
        self.tok = None
        self.model = None

    @property
    def loaded(self) -> bool:
        return self.model is not None

    def load(self) -> None:
        mp = ROOT / self.model_path
        model_id = str(mp) if mp.exists() else self.model_path
        print(f"[engine] loading {model_id}", flush=True)
        tok = AutoTokenizer.from_pretrained(model_id, trust_remote_code=True)
        if tok.pad_token is None:
            tok.pad_token = tok.eos_token

        # device fallback: CUDA -> Apple MPS -> CPU
        if torch.cuda.is_available():
            device, dtype = "cuda", torch.bfloat16
            model = AutoModelForCausalLM.from_pretrained(
                model_id, torch_dtype=dtype, device_map={"": 0},
                attn_implementation="sdpa", trust_remote_code=True)
        else:
            mps = getattr(torch.backends, "mps", None)
            if mps is not None and mps.is_available():
                device, dtype = "mps", torch.float16
            else:
                device, dtype = "cpu", torch.float32
            model = AutoModelForCausalLM.from_pretrained(
                model_id, torch_dtype=dtype, attn_implementation="sdpa",
                trust_remote_code=True).to(device)
        print(f"[engine] device={device} dtype={dtype}", flush=True)
        if self.adapter:
            ap = ROOT / self.adapter
            if ap.exists():
                print(f"[engine] attaching adapter {ap}", flush=True)
                model = PeftModel.from_pretrained(model, str(ap))
        model.eval()
        self.tok, self.model = tok, model
        self.device = device
        print("[engine] ready", flush=True)

    def unload(self) -> None:
        self.model = None
        self.tok = None
        gc.collect()
        try:
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except Exception:
            pass

    def _eos_ids(self) -> list[int]:
        ids = [self.tok.eos_token_id, self.tok.convert_tokens_to_ids("<|im_end|>")]
        return sorted({i for i in ids if isinstance(i, int) and i >= 0})

    def generate(self, messages: list[dict], max_new: int = 420,
                 temperature: float = 0.85, top_p: float = 0.92,
                 min_new: int = 0, repetition_penalty: float | None = None,
                 no_repeat_ngram_size: int | None = None) -> str:
        if self.model is None:
            raise RuntimeError("model not loaded")
        rp = getattr(self, "repetition_penalty", 1.06) if repetition_penalty is None else repetition_penalty
        nr = getattr(self, "no_repeat_ngram_size", 0) if no_repeat_ngram_size is None else no_repeat_ngram_size
        try:
            prompt = self.tok.apply_chat_template(
                messages, tokenize=False, add_generation_prompt=True, enable_thinking=False)
        except TypeError:
            prompt = self.tok.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
        inputs = self.tok(prompt, return_tensors="pt").to(self.model.device)
        gen_kw = dict(
            max_new_tokens=max(32, min(max_new, 1500)),
            min_new_tokens=max(0, min(min_new, max_new - 8)),
            do_sample=temperature > 0.05,
            temperature=max(0.05, temperature),
            top_p=top_p,
            repetition_penalty=rp,
            eos_token_id=self._eos_ids(),
            pad_token_id=self.tok.pad_token_id or self.tok.eos_token_id,
        )
        if nr:
            gen_kw["no_repeat_ngram_size"] = int(nr)
        with self.lock, torch.no_grad():
            out = self.model.generate(**inputs, **gen_kw)
        text = self.tok.decode(out[0][inputs["input_ids"].shape[1]:], skip_special_tokens=True)
        return clean_output(text)
