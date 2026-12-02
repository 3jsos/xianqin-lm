"""Build the tone-SFT set: six 辞气 seeds + classical replay.

Each seed becomes one training row whose system prompt carries that tone's
instruction (same text the server uses at inference). Classical rows are mixed
in so the adapter does not forget how to write plain 文言.
"""

from __future__ import annotations

import json
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLEAN = ROOT / "data" / "clean"
SEEDS = ROOT / "data" / "seed" / "tone_seed.json"
OUT = CLEAN / "tone_sft.jsonl"

import sys

sys.path.insert(0, str(ROOT / "serve"))
from prompts import MODE_HINTS, MODE_NAMES, WENYAN_SPEC  # noqa: E402


def main() -> None:
    data = json.loads(SEEDS.read_text(encoding="utf-8"))["seeds"]
    random.seed(42)
    rows = []
    for s in data:
        tone = s["tone"]
        system = (WENYAN_SPEC.replace("篇幅按指定档位：小礼约150到250字，成礼约300到420字，大礼约550到650字。", "")
                  + f"\n本次辞气：{MODE_NAMES[tone]}。{MODE_HINTS[tone]}")
        for _ in range(6):
            rows.append({"task": "tone", "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": s["user"]},
                {"role": "assistant", "content": s["wenyan"]},
            ]})

    classical = [json.loads(l) for l in (CLEAN / "sft.jsonl").read_text(encoding="utf-8").splitlines()]
    classical = [c for c in classical if c["task"] in ("write_classical", "continue")]
    random.shuffle(classical)
    rows.extend(classical[:1400])

    random.shuffle(rows)
    with OUT.open("w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"tone rows {len(data) * 6}, classical 1400, total {len(rows)} -> {OUT}")


if __name__ == "__main__":
    main()
