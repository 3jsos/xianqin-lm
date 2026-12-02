"""Build the instruction set for the 文言 model (v2).

Task families:
  write_classical : "以《尚书》文法作一段西周之文" -> real passage (era-weighted)
  continue        : first 40% of a passage -> remainder (era-weighted)
  to_wenyan       : modern sentence -> hand-written 先秦文言 (24 seeds x repeats)
  to_plain        : 文言 -> human paraphrase

Era weighting follows the corpus: 西周 6 > 春秋 3 > 战国 1.8 > 秦汉 1.
"""

from __future__ import annotations

import argparse
import json
import random
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLEAN = ROOT / "data" / "clean"
SEED = ROOT / "data" / "seed" / "wenyan_seed.json"

STYLE_SYSTEM = (
    "你是先秦文言的作者。行文取法三代两汉：虚词各得其位，句读长短相间，"
    "叙事简而有节，议论质而有据。不作后世骈俪语，不用白话，不加解释。"
)
CONTINUE_SYSTEM = "续写先秦文言。承接前文语气与句法，不另起题目，不作注解。"

WENYAN_SPEC = (
    "你是先秦文言的作者。把用户的现代中文改写成先秦文言（雅言）："
    "以《论语》《孟子》的句法为骨，虚词各得其位，多用短句与对举；"
    "先举一喻或旧事，再落到眼前之事，末以判断或反问收住。"
    "不得用白话虚词（的了呢吧吗），不写成现代白话，不伪造经典出处，"
    "不加标题与 Markdown，篇幅约 100 到 180 字。"
)
PLAIN_SPEC = (
    "你是释礼官。把文言翻回清楚、短平的人话：第一句直接说意思，"
    "删去典故与比喻，保留原文的人称、对象、态度与诉求；"
    "不续写文言，不新增事实，不加标题与 Markdown。"
)

ERA_WEIGHT = {"西周": 6.0, "春秋": 3.0, "战国": 1.8, "秦": 1.0, "秦汉": 1.0, "汉初": 1.0}


def load_passages(splits: dict) -> tuple[dict, dict]:
    by_book: dict[str, list[dict]] = defaultdict(list)
    era_of: dict[str, str] = {}
    wanted = set(splits["train"])
    with (CLEAN / "passages.jsonl").open(encoding="utf-8") as fh:
        for line in fh:
            r = json.loads(line)
            if r["book"] in wanted and r.get("cpt", True):
                by_book[r["book"]].append(r)
                era_of[r["book"]] = r["era"]
    return by_book, era_of


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--per-book", type=int, default=90)
    ap.add_argument("--min-chars", type=int, default=40)
    ap.add_argument("--max-chars", type=int, default=300)
    ap.add_argument("--style-rows", type=int, default=7000)
    ap.add_argument("--seed-repeat", type=int, default=24)
    ap.add_argument("--out", default="data/clean/sft.jsonl")
    args = ap.parse_args()

    random.seed(42)
    splits = json.loads((CLEAN / "splits.json").read_text(encoding="utf-8"))
    by_book, era_of = load_passages(splits)
    rows = []

    # --- classical tasks, era-weighted -------------------------------
    pool: list[tuple[dict, str]] = []
    for book, items in by_book.items():
        cand = [r for r in items if args.min_chars <= r["chars"] <= args.max_chars]
        random.shuffle(cand)
        for r in cand[: args.per_book]:
            pool.append((r, era_of.get(book, "秦汉")))
    print(f"classical pool {len(pool):,} passages")

    weights = [ERA_WEIGHT.get(e, 1.0) for _, e in pool]
    picked = random.choices(pool, weights=weights, k=min(args.style_rows, len(pool) * 3))
    for r, era in picked:
        t = r["text"]
        rows.append({
            "task": "write_classical",
            "era": era,
            "messages": [
                {"role": "system", "content": STYLE_SYSTEM + f"本次取法《{r['book']}》。"},
                {"role": "user", "content": f"以《{r['book']}》的文法，作一段{r['category']}之文。"},
                {"role": "assistant", "content": t},
            ],
        })
        cut = max(18, int(len(t) * 0.4))
        rows.append({
            "task": "continue",
            "era": era,
            "messages": [
                {"role": "system", "content": CONTINUE_SYSTEM},
                {"role": "user", "content": t[:cut]},
                {"role": "assistant", "content": t[cut:]},
            ],
        })

    # --- product tasks -------------------------------------------------
    seed = json.loads(SEED.read_text(encoding="utf-8"))["pairs"]
    for _ in range(args.seed_repeat):
        for p in seed:
            rows.append({
                "task": "to_wenyan",
                "messages": [
                    {"role": "system", "content": WENYAN_SPEC},
                    {"role": "user", "content": p["user"]},
                    {"role": "assistant", "content": p["wenyan"]},
                ],
            })
            rows.append({
                "task": "to_plain",
                "messages": [
                    {"role": "system", "content": PLAIN_SPEC},
                    {"role": "user", "content": p["wenyan"]},
                    {"role": "assistant", "content": p["plain"]},
                ],
            })

    random.shuffle(rows)
    out = ROOT / args.out
    with out.open("w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    counts = defaultdict(int)
    eras = defaultdict(int)
    for r in rows:
        counts[r["task"]] += 1
        eras[r.get("era", "-")] += 1
    print(f"wrote {len(rows):,} -> {out}")
    print(dict(counts), "era shares:", dict(eras))


if __name__ == "__main__":
    main()
