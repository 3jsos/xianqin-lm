"""Build the SFT set for 斥责/对骂 fidelity, mixed with tone and plain data."""

from __future__ import annotations

import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "serve"))

from prompts import MODE_HINTS, MODE_NAMES, PLAIN_SPEC, WENYAN_SPEC  # noqa: E402

BASE = WENYAN_SPEC.replace("篇幅按指定档位：片言约100字，斐然约400字，大哉问约800字。", "")
INSULT_SYS = (BASE + f"\n本次辞气：{MODE_NAMES['fire']}。{MODE_HINTS['fire']}"
              "\n原话是当面斥责：以第二人称（汝/尔/子/竖子）直斥，保留强度；"
              "用“竖子”“尔愚甚矣”“不足与谋”一类先秦斥语，不用现代脏话，不改第三人称。")
PLAIN_INSULT = PLAIN_SPEC + "\n原文是当面斥责：第一句写“我在骂你”，再直说骂的是什么；保留对象与强度。"


def main() -> None:
    data = json.loads((ROOT / "data/seed/insult_seed.json").read_text(encoding="utf-8"))["pairs"]
    random.seed(42)
    rows = []
    for p in data:
        for _ in range(6):
            rows.append({"task": "insult", "messages": [
                {"role": "system", "content": INSULT_SYS},
                {"role": "user", "content": p["user"]},
                {"role": "assistant", "content": p["wenyan"]},
            ]})
            rows.append({"task": "insult_plain", "messages": [
                {"role": "system", "content": PLAIN_INSULT},
                {"role": "user", "content": p["wenyan"]},
                {"role": "assistant", "content": p["plain"]},
            ]})

    tone = json.loads((ROOT / "data/seed/tone_seed.json").read_text(encoding="utf-8"))["seeds"]
    for s in tone:
        system = BASE + f"\n本次辞气：{MODE_NAMES[s['tone']]}。{MODE_HINTS[s['tone']]}"
        rows.append({"task": "tone", "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": s["user"]},
            {"role": "assistant", "content": s["wenyan"]},
        ]})

    pairs = json.loads((ROOT / "data/seed/wenyan_seed.json").read_text(encoding="utf-8"))["pairs"]
    extra = json.loads((ROOT / "data/seed/preserve_seed.json").read_text(encoding="utf-8"))["pairs"]
    for p in pairs + extra:
        rows.append({"task": "preserve", "messages": [
            {"role": "system", "content": BASE + f"\n本次辞气：{MODE_NAMES['forest']}。{MODE_HINTS['forest']}"},
            {"role": "user", "content": p["user"]},
            {"role": "assistant", "content": p["wenyan"]},
        ]})
        rows.append({"task": "preserve_plain", "messages": [
            {"role": "system", "content": PLAIN_SPEC},
            {"role": "user", "content": p["wenyan"]},
            {"role": "assistant", "content": p["plain"]},
        ]})

    classical = [json.loads(l) for l in (ROOT / "data/clean/sft.jsonl").read_text(encoding="utf-8").splitlines()]
    classical = [c for c in classical if c["task"] in ("write_classical", "continue")]
    random.shuffle(classical)
    rows.extend(classical[:500])

    random.shuffle(rows)
    out = ROOT / "data/clean/insult_sft.jsonl"
    with out.open("w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"{len(rows)} rows -> {out}")


if __name__ == "__main__":
    main()
