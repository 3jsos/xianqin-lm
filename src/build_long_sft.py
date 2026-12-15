"""Build long-form classical continuation SFT sets from real pre-Qin passages.

The local 8GB card can only consider short long-form targets (~400 chars);
the 800-char set is for a 24GB cloud run (seq 1024+).

    python src/build_long_sft.py --out400 data/clean/long_sft_400.jsonl \
        --out800 data/clean/long_sft_800.jsonl
"""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLEAN = ROOT / "data" / "clean"

CONTINUE_SYSTEM = (
    "续写先秦文言。承接前文语气与句法，不另起题目，不作注解。"
)


def load_train_passages() -> list[dict]:
    splits = json.loads((CLEAN / "splits.json").read_text(encoding="utf-8"))
    wanted = set(splits["train"])
    rows = []
    for line in (CLEAN / "passages.jsonl").read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        if r.get("cpt", True) and r["book"] in wanted and r["era"] in ("西周", "春秋", "战国"):
            rows.append(r)
    return rows


def make_set(rows: list[dict], lo: int, hi: int, n: int, prefix_frac: float, seed: int) -> list[dict]:
    rng = random.Random(seed)
    cand = [r for r in rows if lo <= len(r["text"]) <= hi]
    rng.shuffle(cand)
    out = []
    for r in cand:
        t = r["text"]
        cut = max(20, int(len(t) * prefix_frac))
        prefix, suffix = t[:cut], t[cut:]
        if len(suffix) < lo * 0.65:
            continue
        out.append({
            "task": "long_continue",
            "source_book": r["book"],
            "era": r["era"],
            "messages": [
                {"role": "system", "content": CONTINUE_SYSTEM},
                {"role": "user", "content": prefix},
                {"role": "assistant", "content": suffix},
            ],
        })
        if len(out) >= n:
            break
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out400", default="data/clean/long_sft_400.jsonl")
    ap.add_argument("--out800", default="data/clean/long_sft_800.jsonl")
    ap.add_argument("--n400", type=int, default=120)
    ap.add_argument("--n800", type=int, default=60)
    args = ap.parse_args()
    rows = load_train_passages()
    print("train pre-Qin passages", len(rows))

    s400 = make_set(rows, 360, 520, args.n400, 0.16, seed=20261215)
    s800 = make_set(rows, 720, 950, args.n800, 0.15, seed=20261216)
    for path, data in ((args.out400, s400), (args.out800, s800)):
        p = ROOT / path
        with p.open("w", encoding="utf-8") as fh:
            for r in data:
                fh.write(json.dumps(r, ensure_ascii=False) + "\n")
        chars = [sum(len(m["content"]) for m in r["messages"]) for r in data]
        print(f"{path}: {len(data)} rows, avg total chars {sum(chars)/max(1,len(chars)):.0f}")


if __name__ == "__main__":
    main()
