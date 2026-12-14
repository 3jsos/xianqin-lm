"""Overnight 2026-12-15: local 8GB max-compute run.

Plan B chosen by user:
  1. retrain CPT from the cleaned corpus, budget 8M chars-tokens (~8.6M tokens)
  2. clean SFT chain (base -> tone -> preserve -> insult)
  3. A/B smoke evaluation against production v0.3.1
  4. package a v0.3.2 candidate zip + report; DO NOT touch the live adapter / release.

Run:
    python scripts/overnight_20261215.py [--dry-run]

Outputs:
    out/overnight-20261215/...
    reports/overnight-20261215/{run.log,SUMMARY.md,eval-old.json,eval-new.json}
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import traceback
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STAMP = "20261215"
OUT = ROOT / "out" / f"overnight-{STAMP}"
REPORT = ROOT / "reports" / f"overnight-{STAMP}"
BACKUP = ROOT / "out" / "backups" / f"{STAMP}-before-overnight"
PROD_ADAPTER = ROOT / "out" / "wenyan-sft" / "adapter"
CPT_BUDGET = 8_000_000
CPT_SEQ = 256
SFT_SEQ = 320
RELEASE_ZIP = ROOT / "release" / "adapter_qwen35_2b_wenyan_v3_2_candidate.zip"

REPORT.mkdir(parents=True, exist_ok=True)
if sys.stdout is None:
    sys.stdout = open(REPORT / "console.log", "a", encoding="utf-8", buffering=1)
if sys.stderr is None:
    sys.stderr = open(REPORT / "console.err.log", "a", encoding="utf-8", buffering=1)

RUN_LOG = REPORT / "run.log"


def log(msg: str) -> None:
    line = f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}"
    print(line, flush=True)
    with RUN_LOG.open("a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def run_stream(cmd: list[str], log_name: str, timeout: float | None = None) -> int:
    """Run a child process, stream combined output to a stage log, return rc."""
    log_path = REPORT / log_name
    log(f"$ {' '.join(cmd)}")
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    t0 = time.time()
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write(f"\n===== {time.strftime('%Y-%m-%d %H:%M:%S')} =====\n")
        fh.write("$ " + " ".join(cmd) + "\n")
        proc = subprocess.Popen(cmd, cwd=str(ROOT), stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                                errors="replace", bufsize=1, env=env)
        try:
            if proc.stdout is not None:
                for line in proc.stdout:
                    fh.write(line)
                    fh.flush()
                    if line.strip():
                        print("  " + line.rstrip(), flush=True)
            rc = proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            proc.kill()
            rc = 124
            fh.write("\n[eval] TIMEOUT, killed\n")
        except Exception:
            proc.kill()
            raise
    log(f"exit={rc} elapsed={(time.time()-t0)/60:.1f} min ({log_name})")
    return rc


def preflight() -> None:
    log("===== preflight =====")
    log(f"python={sys.executable} {sys.version.split()[0]}")
    git = ROOT / "tools" / "git" / "cmd" / "git.exe"
    try:
        rev = subprocess.check_output([str(git), "rev-parse", "--short", "HEAD"],
                                      cwd=str(ROOT), text=True).strip()
        log(f"git HEAD={rev}")
    except Exception as exc:  # noqa: BLE001
        log(f"git check failed: {exc}")

    for rel in ["data/models/Qwen3.5-2B/config.json",
                "data/clean/passages.jsonl",
                "data/clean/sft.jsonl", "data/clean/tone_sft.jsonl",
                "data/clean/preserve_sft.jsonl", "data/clean/insult_sft.jsonl",
                "out/wenyan-cpt/adapter/adapter_config.json",
                "out/wenyan-sft/adapter/adapter_model.safetensors"]:
        p = ROOT / rel
        if not p.exists():
            raise RuntimeError(f"missing required file: {rel}")
    log("required data/adapters present")

    # only stop our own old web server; do not touch unrelated processes
    try:
        ps = ("Get-CimInstance Win32_Process -Filter \"Name='pythonw.exe' OR Name='python.exe'\" | "
              "Where-Object { $_.CommandLine -like '*web_server.py*' } | "
              "ForEach-Object { Stop-Process -Id $_.ProcessId -Force }")
        subprocess.run(["powershell", "-NoProfile", "-Command", ps], timeout=30,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        log("stopped any running web_server.py process")
    except Exception as exc:  # noqa: BLE001
        log(f"web server stop skipped: {exc}")

    try:
        smi = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=name,memory.total,memory.used,memory.free",
             "--format=csv,noheader"], text=True, timeout=20).strip()
        log(f"gpu: {smi}")
        free_mb = 0
        for part in smi.split(","):
            if "MiB" in part:
                free_mb = int(part.replace("MiB", "").strip())
        if free_mb and free_mb < 5000:
            log(f"WARNING: free GPU memory {free_mb} MiB < 5000 MiB; training may OOM")
    except Exception as exc:  # noqa: BLE001
        log(f"nvidia-smi failed: {exc}")

    try:
        usage = shutil.disk_usage(str(ROOT))
        log(f"disk free {usage.free/1e9:.1f} GB")
        if usage.free < 5e9:
            log("WARNING: low disk free (<5 GB)")
    except Exception as exc:  # noqa: BLE001
        log(f"disk check failed: {exc}")

    if OUT.exists():
        old = OUT.with_name(OUT.name + f"-prev-{time.strftime('%H%M%S')}")
        OUT.rename(old)
        log(f"existing output dir moved to {old}")
    OUT.mkdir(parents=True, exist_ok=True)

    if not BACKUP.exists():
        BACKUP.mkdir(parents=True, exist_ok=True)
        shutil.copytree(PROD_ADAPTER, BACKUP / "wenyan-sft-adapter")
        for f in ["train_meta.json", "tokenizer"]:
            src = ROOT / "out" / "wenyan-sft" / f
            if src.exists():
                dst = BACKUP / f"wenyan-sft-{f}"
                if src.is_dir():
                    shutil.copytree(src, dst)
                else:
                    shutil.copy2(src, dst)
        log(f"backed up production v0.3.1 adapter -> {BACKUP}")
    else:
        log(f"backup already exists: {BACKUP}")


def stage_cpt() -> dict:
    log("===== stage 1: CPT 8M tokens on cleaned corpus =====")
    t0 = time.time()
    rc = run_stream([
        sys.executable, "train/train_cpt_fast.py",
        "--model-path", "data/models/Qwen3.5-2B",
        "--out", f"out/overnight-{STAMP}/cpt",
        "--token-budget", str(CPT_BUDGET),
        "--seq-len", str(CPT_SEQ), "--accum", "4", "--lr", "2e-4",
    ], "cpt.log", timeout=6.0 * 3600)
    if rc != 0:
        raise RuntimeError(f"CPT failed rc={rc}; see reports/overnight-{STAMP}/cpt.log")
    meta_path = OUT / "cpt" / "train_meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    meta["wall_minutes"] = round((time.time() - t0) / 60, 1)
    log(f"CPT done: {meta}")
    return meta


def stage_sft() -> list[dict]:
    log("===== stage 2: clean SFT chain =====")
    stages = [
        ("sft-base", "data/clean/sft.jsonl", f"out/overnight-{STAMP}/cpt/adapter",
         f"out/overnight-{STAMP}/sft-base", "5e-5"),
        ("tone", "data/clean/tone_sft.jsonl", f"out/overnight-{STAMP}/sft-base/adapter",
         f"out/overnight-{STAMP}/tone", "3e-5"),
        ("preserve", "data/clean/preserve_sft.jsonl", f"out/overnight-{STAMP}/tone/adapter",
         f"out/overnight-{STAMP}/preserve", "3e-5"),
        ("insult", "data/clean/insult_sft.jsonl", f"out/overnight-{STAMP}/preserve/adapter",
         f"out/overnight-{STAMP}/final", "3e-5"),
    ]
    metas = []
    for name, data, init, out, lr in stages:
        log(f"--- SFT {name} ---")
        t0 = time.time()
        rc = run_stream([
            sys.executable, "train/train_sft_fast.py",
            "--model-path", "data/models/Qwen3.5-2B",
            "--init-adapter", init, "--data", data, "--out", out,
            "--seq-len", str(SFT_SEQ), "--lr", lr, "--epochs", "1",
        ], f"sft-{name}.log", timeout=2.5 * 3600)
        if rc != 0:
            raise RuntimeError(f"SFT {name} failed rc={rc}; see reports/overnight-{STAMP}/sft-{name}.log")
        mp = ROOT / out / "train_meta.json"
        meta = json.loads(mp.read_text(encoding="utf-8")) if mp.exists() else {}
        meta.update({"stage": name, "wall_minutes": round((time.time() - t0) / 60, 1)})
        log(f"SFT {name} done: {meta}")
        metas.append(meta)
    return metas


def stage_eval() -> dict:
    log("===== stage 3: A/B smoke evaluation =====")
    old_json = REPORT / "eval-old.json"
    new_json = REPORT / "eval-new.json"
    if not old_json.exists():
        rc = run_stream([sys.executable, "scripts/overnight_eval.py",
                         "--adapter", "out/wenyan-sft/adapter",
                         "--out", str(old_json.relative_to(ROOT)), "--label", "v0.3.1"],
                        "eval-old.log", timeout=1500)
        if rc != 0:
            log("WARNING: old eval failed")
    else:
        log(f"old eval already exists: {old_json}")
    rc = run_stream([sys.executable, "scripts/overnight_eval.py",
                     "--adapter", f"out/overnight-{STAMP}/final/adapter",
                     "--out", str(new_json.relative_to(ROOT)), "--label", "overnight-v3.2-candidate"],
                    "eval-new.log", timeout=1500)
    if rc != 0:
        log("WARNING: new eval failed")
    out = {}
    for k, p in (("old", old_json), ("new", new_json)):
        if p.exists():
            out[k] = json.loads(p.read_text(encoding="utf-8"))
    return out


def stage_package() -> str | None:
    log("===== stage 4: package candidate (no publish) =====")
    src = OUT / "final" / "adapter"
    needed = ["adapter_config.json", "adapter_model.safetensors"]
    if not all((src / n).exists() for n in needed):
        log("candidate adapter missing; skip zip")
        return None
    RELEASE_ZIP.parent.mkdir(parents=True, exist_ok=True)
    tmp = RELEASE_ZIP.with_suffix(".zip.tmp")
    t0 = time.time()
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for n in needed + [p.name for p in src.iterdir() if p.is_file() and p.name not in needed]:
            zf.write(src / n, arcname=n)
    tmp.replace(RELEASE_ZIP)
    log(f"candidate zip: {RELEASE_ZIP} ({RELEASE_ZIP.stat().st_size/1e6:.1f} MB, "
        f"{(time.time()-t0)/60:.1f} min)")
    return str(RELEASE_ZIP.relative_to(ROOT))


def _eval_table(ev: dict) -> str:
    rows = ["| case | old chars/s | old markup | new chars/s | new markup | new quote |",
            "| --- | ---: | --- | ---: | --- | --- |"]
    old = {r["name"]: r for r in ev.get("old", {}).get("results", [])}
    new = {r["name"]: r for r in ev.get("new", {}).get("results", [])}
    for name in [r["name"] for r in ev.get("new", {}).get("results", [])] or list(old):
        a, b = old.get(name, {}), new.get(name, {})
        q = (b.get("quote") or {}).get("text", "")
        rows.append(f"| {name} | {a.get('chars','-')}/{a.get('elapsed_s','-')} | {a.get('markup','-')} | "
                    f"{b.get('chars','-')}/{b.get('elapsed_s','-')} | {b.get('markup','-')} | {q[:24]} |")
    return "\n".join(rows)


def write_summary(status: str, cpt: dict | None, sfts: list[dict], ev: dict,
                  package: str | None, error: str | None = None) -> None:
    lines = [f"# 凌晨优化运行报告（{STAMP}）", "",
             f"- 状态：**{status}**",
             f"- 运行时间：{time.strftime('%Y-%m-%d %H:%M:%S')}",
             f"- 方案：B（本机 8GB 拉满算力）— CPT 8M budget + 清洗 SFT 全链 + A/B 评测；未发布 release。",
             f"- 生产 adapter 未动：`out/wenyan-sft/adapter`（v0.3.1）；备份：`{BACKUP.relative_to(ROOT)}`", ""]
    if error:
        lines += ["## 错误", "", "```", error, "```", ""]
    if cpt:
        lines += ["## CPT", "",
                  f"- tokens: {cpt.get('tokens')}；steps: {cpt.get('steps')}；"
                  f"minutes: {cpt.get('minutes')}；budget: {cpt.get('token_budget')}",
                  f"- meta: `out/overnight-{STAMP}/cpt/train_meta.json`", ""]
    if sfts:
        lines += ["## SFT 链", "", "| 阶段 | rows | steps | 分钟 |", "| --- | ---: | ---: | ---: |"]
        for m in sfts:
            lines.append(f"| {m.get('stage')} | {m.get('rows')} | {m.get('steps')} | {m.get('minutes')} |")
        lines.append("")
    if ev:
        lines += ["## 冒烟 A/B（旧 v0.3.1 → 新 candidate）", "",
                  "固定 5 条（片言/善哉问/大哉问/斥责/释礼），同一流水线。", "",
                  _eval_table(ev), ""]
        files = ["eval-old.json", "eval-new.json"]
        lines += ["完整文本见：" + "、".join(f"`reports/overnight-{STAMP}/{f}`" for f in files), ""]
        old_bad = sum(1 for r in ev.get("old", {}).get("results", []) if r.get("markup"))
        new_bad = sum(1 for r in ev.get("new", {}).get("results", []) if r.get("markup"))
        lines += [f"- markup hits: old {old_bad} / new {new_bad}",
                  f"- ok: old {sum(1 for r in ev.get('old',{}).get('results',[]) if r.get('ok'))}/"
                  f"{len(ev.get('old',{}).get('results',[]))}；new "
                  f"{sum(1 for r in ev.get('new',{}).get('results',[]) if r.get('ok'))}/"
                  f"{len(ev.get('new',{}).get('results',[]))}", ""]
    if package:
        lines += ["## 候选包", "",
                  f"- `{package}`（待人工审核，未上传、未改 Release）", ""]
    lines += ["## 说明与下一步", "",
              "- 本轮**没有**做 800+ 种子扩写与 400/800 字长文 SFT：本机 8GB 无法跑 seq 1024–1280 的长文 SFT，且新种子/长文数据尚未准备。",
              "- 候选适配器只在 `out/overnight-20261215/final/adapter`；确认评测后再决定是否升级为 v0.3.2 并上传。",
              "- 下一步：人工看 eval 文本 → 若通过，v0.3.2 发布；然后按原计划补长文数据（云 24GB）。", ""]
    (REPORT / "SUMMARY.md").write_text("\n".join(lines), encoding="utf-8")
    log(f"wrote {REPORT / 'SUMMARY.md'}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    log(f"===== overnight {STAMP} start (dry_run={args.dry_run}) =====")
    cpt = None
    sfts: list[dict] = []
    ev: dict = {}
    package = None
    error = None
    status = "failed"
    try:
        preflight()
        if args.dry_run:
            log("dry run: preflight only")
            status = "dry-run-ok"
            write_summary(status, None, [], {}, None)
            return 0
        cpt = stage_cpt()
        sfts = stage_sft()
        ev = stage_eval()
        package = stage_package()
        status = "completed"
    except Exception as exc:  # noqa: BLE001
        error = f"{type(exc).__name__}: {exc}\n" + traceback.format_exc()
        log("FAILED: " + error)
    finally:
        try:
            write_summary(status, cpt, sfts, ev, package, error)
        except Exception:  # noqa: BLE001
            log("failed to write summary:\n" + traceback.format_exc())
    return 0 if status == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
