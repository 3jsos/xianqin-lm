#!/usr/bin/env python3
"""One-command setup for xianqin-lm.

    python bootstrap.py                 # install deps + base model + adapter
    python bootstrap.py --check         # only report what is missing
    HF_ENDPOINT=https://hf-mirror.com python bootstrap.py

After it finishes:

    python serve/web_server.py --port 8770 --open
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MODEL_REPO = "Qwen/Qwen3.5-2B"
MODEL_DIR = "data/models/Qwen3.5-2B"
ADAPTER_DIR = "out/wenyan-sft/adapter"


def have_deps() -> bool:
    return all(importlib.util.find_spec(m) is not None for m in ("torch", "transformers", "peft"))


def main() -> int:
    ap = argparse.ArgumentParser(description="Install dependencies, base model and adapter")
    ap.add_argument("--skip-deps", action="store_true")
    ap.add_argument("--skip-model", action="store_true")
    ap.add_argument("--skip-adapter", action="store_true")
    ap.add_argument("--endpoint", default=os.environ.get("HF_ENDPOINT", ""),
                    help="HuggingFace-compatible endpoint, e.g. https://hf-mirror.com")
    ap.add_argument("--model-repo", default=MODEL_REPO)
    ap.add_argument("--check", action="store_true", help="only report status")
    args = ap.parse_args()

    if sys.version_info < (3, 10):
        print("需要 Python 3.10+，当前是 %s" % sys.version.split()[0])
        return 1

    model_ok = (ROOT / MODEL_DIR / "config.json").exists()
    adapter_ok = (ROOT / ADAPTER_DIR / "adapter_model.safetensors").exists()
    deps_ok = have_deps()
    print(f"Python {sys.version.split()[0]}")
    print(f"dependencies : {'ok' if deps_ok else 'missing'}")
    print(f"base model   : {'ok' if model_ok else 'missing'}  ({MODEL_DIR})")
    print(f"adapter      : {'ok' if adapter_ok else 'missing'}  ({ADAPTER_DIR})")
    if args.check:
        return 0 if (deps_ok and model_ok and adapter_ok) else 1

    if not args.skip_deps and not deps_ok:
        print("\n[i] 安装依赖（torch 等，约 4.6 GB，首次较慢）……")
        cmd = [sys.executable, "-m", "pip", "install", "-r", str(ROOT / "requirements.txt")]
        if subprocess.call(cmd) != 0:
            print("[x] 依赖安装失败；可先手动执行 pip install -r requirements.txt")
            return 1

    if not args.skip_model and not model_ok:
        print(f"\n[i] 下载基座模型 {args.model_repo}（约 4.6 GB，可断点续传）……")
        cmd = [sys.executable, str(ROOT / "src/download_model.py"), args.model_repo, MODEL_DIR]
        if args.endpoint:
            cmd += ["--endpoint", args.endpoint]
        if subprocess.call(cmd) != 0:
            print("[x] 基座下载失败。可换镜像重试："
                  "HF_ENDPOINT=https://hf-mirror.com python bootstrap.py")
            return 1

    if not args.skip_adapter and not adapter_ok:
        print("\n[i] 下载已训练的 LoRA adapter（约 154 MB）……")
        if subprocess.call([sys.executable, str(ROOT / "src/fetch_adapter.py")]) != 0:
            print("[x] adapter 下载失败；可手动从 GitHub Releases 下载后解压到 "
                  f"{ADAPTER_DIR}")
            return 1

    print("\n[done] 环境就绪。启动：")
    print("    python serve/web_server.py --port 8770 --open")
    print("或者 Windows 双击 启动.bat / macOS 双击 start.command")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
