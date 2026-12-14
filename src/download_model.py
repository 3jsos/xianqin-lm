"""Resilient model downloader (direct HTTP, resumes, retries).

Supports a mirror endpoint, e.g.:

    python src/download_model.py Qwen/Qwen3.5-2B data/models/Qwen3.5-2B \
        --endpoint https://hf-mirror.com

The endpoint can also be given with the HF_ENDPOINT environment variable.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
UA = {"User-Agent": "xianqin-lm-research/1.0"}
DEFAULT_ENDPOINT = os.environ.get("HF_ENDPOINT", "https://huggingface.co")


def list_files(repo: str, endpoint: str) -> list[str]:
    url = f"{endpoint.rstrip('/')}/api/models/{repo}"
    r = requests.get(url, headers=UA, timeout=30)
    r.raise_for_status()
    return [s["rfilename"] for s in r.json()["siblings"]]


def download(repo: str, name: str, dest: Path, endpoint: str) -> None:
    url = f"{endpoint.rstrip('/')}/{repo}/resolve/main/{name}"
    dest.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(6):
        have = dest.stat().st_size if dest.exists() else 0
        headers = dict(UA)
        if have:
            headers["Range"] = f"bytes={have}-"
        try:
            with requests.get(url, headers=headers, stream=True, timeout=90) as r:
                if r.status_code == 416:
                    return
                r.raise_for_status()
                total = int(r.headers.get("Content-Length", 0)) + have
                mode = "ab" if have and r.status_code == 206 else "wb"
                if mode == "wb":
                    have = 0
                with dest.open(mode) as fh:
                    for chunk in r.iter_content(1 << 20):
                        fh.write(chunk)
            print(f"  ok {name} {dest.stat().st_size/1e6:.1f} MB", flush=True)
            return
        except Exception as exc:  # noqa: BLE001
            print(f"  retry {attempt+1} {name}: {exc}", flush=True)
            time.sleep(3 * (attempt + 1))
    raise RuntimeError(
        f"failed {name} from {url}; if HuggingFace is unreachable, try "
        f"--endpoint https://hf-mirror.com or download via ModelScope")


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Download a HuggingFace model (resumable)")
    ap.add_argument("repo", help="e.g. Qwen/Qwen3.5-2B")
    ap.add_argument("out", help="destination directory")
    ap.add_argument("--endpoint", default=DEFAULT_ENDPOINT,
                    help="HuggingFace-compatible endpoint (default: HF_ENDPOINT or huggingface.co)")
    ap.add_argument("--list", action="store_true", help="only list files, do not download")
    args = ap.parse_args(argv)

    endpoint = args.endpoint.rstrip("/")
    print(f"endpoint: {endpoint}", flush=True)
    files = [f for f in list_files(args.repo, endpoint)
             if f.endswith((".json", ".safetensors", ".txt", ".model")) and "onnx" not in f]
    print(f"{len(files)} files: {files}", flush=True)
    if args.list:
        return
    dest = ROOT / args.out
    for f in files:
        target = dest / f
        if target.exists() and target.stat().st_size > 0 and not f.endswith(".safetensors"):
            continue
        download(args.repo, f, target, endpoint)
    print("DONE", dest, flush=True)


if __name__ == "__main__":
    main()
