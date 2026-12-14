"""OpenAI-compatible local server for the fine-tuned 先秦两汉 model.

Implements the subset the zhouli-translator route needs:

    POST /v1/chat/completions
    { "model": "...", "messages": [...], "temperature": 0.8, "max_tokens": 700 }

Response mirrors OpenAI's shape so the Next.js app only needs a base-URL swap:

    ZHOULI_BASE_URL=http://127.0.0.1:8765/v1

Run:
    python serve/api_server.py --adapter out/sft-lora/adapter --port 8765
"""

from __future__ import annotations

import argparse
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import torch
from peft import PeftModel
from transformers import AutoModelForCausalLM, AutoTokenizer

ROOT = Path(__file__).resolve().parents[1]
STATE: dict = {}
LOCK = threading.Lock()


def load(model_path: str, adapter: str) -> None:
    mp = ROOT / model_path
    model_id = str(mp) if mp.exists() else model_path
    print(f"loading {model_id} ...", flush=True)
    tok = AutoTokenizer.from_pretrained(model_id, trust_remote_code=True)
    if tok.pad_token is None:
        tok.pad_token = tok.eos_token
    if torch.cuda.is_available():
        dtype = torch.bfloat16
        model = AutoModelForCausalLM.from_pretrained(
            model_id, torch_dtype=dtype, device_map={"": 0}, trust_remote_code=True)
    else:
        mps = getattr(torch.backends, "mps", None)
        if mps is not None and mps.is_available():
            dtype = torch.float16
            device = "mps"
        else:
            dtype = torch.float32
            device = "cpu"
        model = AutoModelForCausalLM.from_pretrained(
            model_id, torch_dtype=dtype, trust_remote_code=True).to(device)
    if adapter:
        print("attaching adapter", adapter, flush=True)
        model = PeftModel.from_pretrained(model, str(ROOT / adapter))
    model.eval()
    STATE.update(model=model, tok=tok)
    print("ready", flush=True)


def generate(messages: list[dict], max_tokens: int, temperature: float, top_p: float) -> str:
    tok, model = STATE["tok"], STATE["model"]
    prompt = tok.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
    inputs = tok(prompt, return_tensors="pt").to(model.device)
    with LOCK, torch.no_grad():
        out = model.generate(
            **inputs,
            max_new_tokens=max(16, min(max_tokens, 1024)),
            do_sample=temperature > 0.05,
            temperature=max(0.05, temperature),
            top_p=top_p,
            repetition_penalty=1.08,
            pad_token_id=tok.pad_token_id or tok.eos_token_id,
        )
    return tok.decode(out[0][inputs["input_ids"].shape[1]:], skip_special_tokens=True).strip()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _json(self, code: int, payload: dict) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(data)

    def do_OPTIONS(self) -> None:  # noqa: N802
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "*")
        self.send_header("Access-Control-Allow-Methods", "POST, GET, OPTIONS")
        self.end_headers()

    def do_GET(self) -> None:  # noqa: N802
        if self.path.startswith(("/health", "/v1/models")):
            self._json(200, {"status": "ok", "model": os.environ.get("MODEL_NAME", "xianqin-2stage")})
        else:
            self._json(404, {"error": "not found"})

    def do_POST(self) -> None:  # noqa: N802
        if not self.path.startswith("/v1/chat/completions"):
            self._json(404, {"error": "not found"})
            return
        length = int(self.headers.get("Content-Length", 0))
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            self._json(400, {"error": {"message": "invalid json"}})
            return
        messages = body.get("messages") or []
        if not messages:
            self._json(400, {"error": {"message": "messages required"}})
            return
        t0 = time.time()
        try:
            text = generate(
                messages,
                int(body.get("max_tokens") or 720),
                float(body.get("temperature", 0.8)),
                float(body.get("top_p", 0.9)),
            )
        except Exception as exc:  # noqa: BLE001
            self._json(500, {"error": {"message": str(exc)}})
            return
        self._json(200, {
            "id": f"chatcmpl-local-{int(t0)}",
            "object": "chat.completion",
            "created": int(t0),
            "model": body.get("model") or "xianqin-2stage",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": text},
                         "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 0, "completion_tokens": len(text), "total_tokens": len(text)},
        })

    def log_message(self, fmt: str, *args) -> None:  # quieter logs
        print(f"{self.address_string()} {fmt % args}", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model-path", default=os.environ.get("MODEL_PATH", "data/models/Qwen2.5-1.5B-Instruct"))
    ap.add_argument("--adapter", default=os.environ.get("ADAPTER_PATH", "out/sft-lora/adapter"))
    ap.add_argument("--host", default=os.environ.get("HOST", "127.0.0.1"))
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8765")))
    args = ap.parse_args()
    load(args.model_path, args.adapter)
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"listening on http://{args.host}:{args.port}/v1", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
