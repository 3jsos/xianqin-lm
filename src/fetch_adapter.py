"""Download and install the latest LoRA adapter from GitHub Releases.

Usage:
    python src/fetch_adapter.py                # latest release -> out/wenyan-sft/adapter
    python src/fetch_adapter.py --check        # only print the resolved asset URL
    python src/fetch_adapter.py --tag v0.3.1   # pin a release
    python src/fetch_adapter.py --url <zip>    # use a direct download URL
"""

from __future__ import annotations

import argparse
import json
import shutil
import tempfile
import zipfile
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_REPO = "3jsos/xianqin-lm"
FALLBACK_TAG = "v0.3.1"
FALLBACK_ASSET = "adapter_qwen35_2b_wenyan_v3_1.zip"
UA = {"User-Agent": "xianqin-lm-bootstrap/1.0", "Accept": "application/vnd.github+json"}


def resolve_asset(repo: str, tag: str | None) -> tuple[str, str]:
    """Return (asset_name, download_url)."""
    api = (f"https://api.github.com/repos/{repo}/releases/tags/{tag}" if tag
           else f"https://api.github.com/repos/{repo}/releases/latest")
    try:
        r = requests.get(api, headers=UA, timeout=30)
        r.raise_for_status()
        release = r.json()
        zips = [a for a in release.get("assets", []) if a.get("name", "").endswith(".zip")]
        zips.sort(key=lambda a: ("adapter" not in a.get("name", ""), a.get("name", "")))
        if zips:
            return zips[0]["name"], zips[0]["browser_download_url"]
    except Exception as exc:  # noqa: BLE001
        print(f"[adapter] GitHub API failed: {exc}", flush=True)
    if not tag:
        url = (f"https://github.com/{repo}/releases/download/{FALLBACK_TAG}/{FALLBACK_ASSET}")
        print(f"[adapter] fallback -> {url}", flush=True)
        return FALLBACK_ASSET, url
    raise RuntimeError(f"no zip asset found for release {tag}")


def download(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    print(f"[adapter] downloading {url}", flush=True)
    with requests.get(url, headers={"User-Agent": UA["User-Agent"]}, stream=True, timeout=120) as r:
        r.raise_for_status()
        total = int(r.headers.get("Content-Length", 0))
        done = 0
        last = 0
        with dest.open("wb") as fh:
            for chunk in r.iter_content(1 << 20):
                fh.write(chunk)
                done += len(chunk)
                if done - last >= 16 << 20:
                    last = done
                    pct = f" ({done * 100 // total}%)" if total else ""
                    print(f"  {done/1e6:.0f} MB{pct}", flush=True)
    print(f"[adapter] downloaded {dest} ({dest.stat().st_size/1e6:.1f} MB)", flush=True)


def extract(zip_path: Path, out_dir: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="xianqin_adapter_") as tmp:
        tmp_path = Path(tmp)
        with zipfile.ZipFile(zip_path) as zf:
            root = tmp_path.resolve()
            for member in zf.infolist():
                target = (tmp_path / member.filename).resolve()
                if root not in target.parents and target != root:
                    raise RuntimeError(f"unsafe zip entry: {member.filename}")
            zf.extractall(tmp_path)
        cfg_files = list(tmp_path.rglob("adapter_config.json"))
        if not cfg_files:
            raise RuntimeError("adapter_config.json not found in the downloaded zip")
        src_dir = cfg_files[0].parent
        out_dir.mkdir(parents=True, exist_ok=True)
        for item in src_dir.iterdir():
            if item.is_file():
                shutil.copy2(item, out_dir / item.name)
    for name in ("adapter_config.json", "adapter_model.safetensors"):
        if not (out_dir / name).exists():
            raise RuntimeError(f"missing {name} after extraction")
    print(f"[adapter] installed to {out_dir}", flush=True)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo", default=DEFAULT_REPO, help="GitHub repo owner/name")
    ap.add_argument("--tag", default=None, help="release tag (default: latest)")
    ap.add_argument("--url", default=None, help="direct zip URL")
    ap.add_argument("--out", default="out/wenyan-sft/adapter")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--check", action="store_true", help="only print the asset URL")
    args = ap.parse_args(argv)

    out_dir = ROOT / args.out
    if (out_dir / "adapter_model.safetensors").exists() and not args.force and not args.check:
        print(f"[adapter] already present: {out_dir}", flush=True)
        return

    if args.url:
        name, url = "adapter.zip", args.url
    else:
        name, url = resolve_asset(args.repo, args.tag)
    print(f"[adapter] asset: {name}\n[adapter] url: {url}", flush=True)
    if args.check:
        return

    with tempfile.TemporaryDirectory(prefix="xianqin_adapter_dl_") as tmp:
        zip_path = Path(tmp) / name
        download(url, zip_path)
        extract(zip_path, out_dir)
    print("[adapter] done", flush=True)


if __name__ == "__main__":
    main()
