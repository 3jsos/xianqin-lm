"""Build the subject-preserving SFT set (triples) mixed with tone seeds.

36 triples = 24 from wenyan_seed.json + 12 from preserve_seed.json.
Each triple yields an ask row (modern -> classical, with an explicit subject
checklist in the system prompt) and a plain row (classical -> modern).

python src/build_preserve_sft.py
"""

from __future__ import annotations

import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLEAN = ROOT / "data" / "clean"
sys.path.insert(0, str(ROOT / "serve"))

from lexicon import anchors  # noqa: E402
from prompts import MODE_HINTS, MODE_NAMES, PLAIN_SPEC, WENYAN_SPEC  # noqa: E402


def main() -> None:
    base = json.loads((ROOT / "data/seed/wenyan_seed.json").read_text(encoding="utf-8"))["pairs"]
    extra = json.loads((ROOT / "data/seed/preserve_seed.json").read_text(encoding="utf-8"))["pairs"]
    pairs = base + extra
    random.seed(42)
    rows = []
    for p in pairs:
        anchors_list = [c for _, c in anchors(p["user"])]
        system = (WENYAN_SPEC.replace("篇幅按指定档位：小礼约150到250字，成礼约300到420字，大礼约550到650字。", "")
                  + f"\n本次辞气：{MODE_NAMES['forest']}。{MODE_HINTS['forest']}")
        if anchors_list:
            system += "\n原话主体（须逐一保留）：" + "、".join(anchors_list[:8])
        for _ in range(4):
            rows.append({"task": "preserve", "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": p["user"]},
                {"role": "assistant", "content": p["wenyan"]},
            ]})
            rows.append({"task": "preserve_plain", "messages": [
                {"role": "system", "content": PLAIN_SPEC},
                {"role": "user", "content": p["wenyan"]},
                {"role": "assistant", "content": p["plain"]},
            ]})

    tone = json.loads((ROOT / "data/seed/tone_seed.json").read_text(encoding="utf-8"))["seeds"]
    for s in tone:
        system = (WENYAN_SPEC.replace("篇幅按指定档位：小礼约150到250字，成礼约300到420字，大礼约550到650字。", "")
                  + f"\n本次辞气：{MODE_NAMES[s['tone']]}。{MODE_HINTS[s['tone']]}")
        rows.append({"task": "tone", "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": s["user"]},
            {"role": "assistant", "content": s["wenyan"]},
        ]})

    classical = [json.loads(l) for l in (CLEAN / "sft.jsonl").read_text(encoding="utf-8").splitlines()]
    classical = [c for c in classical if c["task"] in ("write_classical", "continue")]
    random.shuffle(classical)
    rows.extend(classical[:600])

    random.shuffle(rows)
    out = CLEAN / "preserve_sft.jsonl"
    with out.open("w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"triples {len(pairs)}, total rows {len(rows)} -> {out}")


if __name__ == "__main__":
    main()
