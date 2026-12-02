"""Resilient HuggingFace model downloader (direct HTTP, resumes, retries)."""

from __future__ import annotations

import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
UA = {"User-Agent": "xianqin-lm-research/1.0"}


def list_files(repo: str) -> list[str]:
    url = f"https://huggingface.co/api/models/{repo}"
    r = requests.get(url, headers=UA, timeout=30)
    r.raise_for_status()
    return [s["rfilename"] for s in r.json()["siblings"]]


def download(repo: str, name: str, dest: Path) -> None:
    url = f"https://huggingface.co/{repo}/resolve/main/{name}"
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
    raise RuntimeError(f"failed {name}")


def main(repo: str, out: str) -> None:
    dest = ROOT / out
    files = [f for f in list_files(repo)
             if f.endswith((".json", ".safetensors", ".txt", ".model")) and "onnx" not in f]
    print(f"{len(files)} files: {files}", flush=True)
    for f in files:
        target = dest / f
        if target.exists() and target.stat().st_size > 0 and not f.endswith(".safetensors"):
            continue
        download(repo, f, target)
    print("DONE", dest, flush=True)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "Qwen/Qwen2.5-1.5B-Instruct",
         sys.argv[2] if len(sys.argv) > 2 else "data/models/Qwen2.5-1.5B-Instruct")
