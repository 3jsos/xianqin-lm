"""Run the fixed overnight smoke set against an adapter via the real web pipeline.

    python scripts/overnight_eval.py --adapter out/wenyan-sft/adapter \
        --out reports/overnight-20261215/eval-old.json --label v0.3.1
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "serve"))

import web_server  # noqa: E402
from engine import Engine  # noqa: E402

CASES = [
    {"name": "ask_brief_wind", "text": "室友半夜打游戏开麦，我快疯了",
     "direction": "to_zhouli", "mode": "wind", "level": "brief"},
    {"name": "ask_middle_forest", "text": "朋友借钱不还，我该怎么温言相劝",
     "direction": "to_zhouli", "mode": "forest", "level": "middle"},
    {"name": "ask_long_forest", "text": "有人说会议纪要没人看，这句话怎么评价",
     "direction": "to_zhouli", "mode": "forest", "level": "long"},
    {"name": "insult_brief_fire", "text": "你是傻逼",
     "direction": "to_zhouli", "mode": "fire", "level": "brief"},
    {"name": "plain_explain", "text": "《礼记·曲礼上》曰：“往而不来，非礼也。”何谓也？",
     "direction": "to_plain", "mode": "forest", "level": "brief", "plain_mode": "direct"},
]

BAD_MARKERS = ["{{", "}}", "-{", "}-", "一层推进", "论断清晰", "无多余之辞"]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--adapter", default="out/wenyan-sft/adapter")
    ap.add_argument("--out", required=True)
    ap.add_argument("--label", default="")
    ap.add_argument("--model-path", default="data/models/Qwen3.5-2B")
    ap.add_argument("--only", default="", help="comma separated case names")
    args = ap.parse_args()

    cases = CASES
    if args.only:
        wanted = {x.strip() for x in args.only.split(",") if x.strip()}
        cases = [c for c in CASES if c["name"] in wanted]

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    t_load = time.time()
    web_server.MODEL_PATH = args.model_path
    web_server.ADAPTER_PATH = args.adapter
    web_server.ENGINE = Engine(args.model_path, args.adapter)
    web_server.STATE["ready"] = True
    print(f"[eval] loading {args.adapter}", flush=True)
    web_server.ENGINE.load()
    load_s = round(time.time() - t_load, 1)
    device = str(getattr(web_server.ENGINE, "device", "") or "")
    print(f"[eval] loaded in {load_s}s device={device}", flush=True)

    results = []
    for c in cases:
        t0 = time.time()
        rec = {"name": c["name"], "text": c["text"], "direction": c["direction"],
               "mode": c["mode"], "level": c["level"]}
        try:
            r = web_server.translate(c["text"], c["direction"], c["mode"], c["level"],
                                     c.get("plain_mode", "direct"))
            o = r.get("result", "")
            rec.update({
                "ok": True, "ms": r.get("ms"), "chars": r.get("chars"),
                "result": o, "quote": r.get("quote"),
                "grammar_hard": (r.get("grammar") or {}).get("hard", 0),
                "markup": any(m in o for m in BAD_MARKERS),
                "newline_count": o.count("\n"),
            })
        except Exception as exc:  # noqa: BLE001
            rec.update({"ok": False, "error": f"{type(exc).__name__}: {exc}"})
        rec["elapsed_s"] = round(time.time() - t0, 1)
        results.append(rec)
        print(f"[eval] {c['name']}: ok={rec.get('ok')} chars={rec.get('chars')} "
              f"{rec['elapsed_s']}s markup={rec.get('markup')}", flush=True)

    payload = {"label": args.label, "adapter": args.adapter,
               "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"), "device": device,
               "load_s": load_s, "results": results}
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[eval] wrote {out_path}", flush=True)
    web_server.ENGINE.unload()


if __name__ == "__main__":
    main()
