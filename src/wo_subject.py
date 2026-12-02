"""Where does 我 appear as the SUBJECT in early texts?

Scans the cleaned corpus for clauses whose first word is 我 (optionally after a
conjunction or a quote mark) and groups the hits by book and era, so the
grammar note can cite real passages instead of assertions.
"""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLEAN = ROOT / "data" / "clean"
OUT = ROOT / "reports" / "wo_subject.md"
JSON_OUT = ROOT / "reports" / "wo_subject.json"

# clause-initial 我 (subject), including after a coordinator or quote
SUBJ = re.compile(r"(?:^|[。！？；：“”「」『』、，]|故|然|若|今|曰)(我(?:不|弗|未|无|無|有|欲|将|將|"
                  r"闻|聞|敢|能|为|為|见|見|从|從|行|思|谓|謂|其|乃|则|則|师|師|王|西土|邦|"
                  r"心|事|众|眾|子|小人|君子|先王|后|後)[^。！？]{2,40})")
CLAUSE = re.compile(r"[^。！？；]{2,60}")


def main() -> None:
    rows = [json.loads(l) for l in (CLEAN / "passages.jsonl").read_text(encoding="utf-8").splitlines()]
    per_book = defaultdict(list)
    counts = Counter()
    subj_counts = Counter()
    for r in rows:
        for sent in re.split(r"(?<=[。！？])", r["text"]):
            if "我" not in sent:
                continue
            counts[r["book"]] += sent.count("我")
            m = SUBJ.search(sent)
            if m:
                subj_counts[r["book"]] += 1
                if len(per_book[r["book"]]) < 12:
                    per_book[r["book"]].append({"chapter": r["chapter"], "sentence": sent.strip()})

    cats = {
        "我+否定": re.compile(r"我(?:不|弗|未|无|無|莫)[^。！？]{1,40}"),
        "我+助动词": re.compile(r"我(?:能|敢|欲|将|將|可|当|當|願|愿)[^。！？]{1,40}"),
        "我+动词": re.compile(r"我(?:闻|聞|见|見|思|行|来|來|徂|往|归|歸|从|從|食|饮|飲|曰|谓|謂|知|观|觀)[^。！？]{1,40}"),
        "我+领属/集体": re.compile(r"我(?:师|師|王|邦|西土|有周|众|眾|友|心|事)[^。！？]{1,40}"),
        "我+其/乃/则": re.compile(r"我(?:其|乃|则|則)[^。！？]{1,40}"),
    }
    cat_hits = defaultdict(list)
    for r in rows:
        for sent in re.split(r"(?<=[。！？])", r["text"]):
            for name, pat in cats.items():
                m = pat.search(sent)
                if m and len(cat_hits[name]) < 400:
                    cat_hits[name].append((r["book"], r["chapter"], m.group(0)))

    by_era = defaultdict(lambda: {"occurrences": 0, "subject": 0})
    era_of = {r["book"]: r["era"] for r in rows}
    for book, n in counts.items():
        e = era_of.get(book, "?")
        by_era[e]["occurrences"] += n
        by_era[e]["subject"] += subj_counts.get(book, 0)

    lines = ["# 我 作主语的原文例证", "",
             "判定标准：小句（句号/问号/叹号/分号/冒号/引号之后）以「我」起首，"
             "后接否定词、助动词、动词或「我师/我王/我西土」这类领属结构。", "",
             "## 分书统计", "",
             "| 书 | 我 出现次数 | 其中作主语的小句 |", "| --- | --- | --- |"]
    for book in sorted(counts, key=lambda b: -counts[b]):
        if counts[book] >= 3:
            lines.append(f"| {book} | {counts[book]} | {subj_counts.get(book, 0)} |")
    lines += ["", "## 按时代", "", "| 时代 | 我 出现 | 作主语 |", "| --- | --- | --- |"]
    for era in ("西周", "春秋", "战国", "秦汉"):
        if era in by_era:
            lines.append(f"| {era} | {by_era[era]['occurrences']} | {by_era[era]['subject']} |")

    lines += ["", "## 原文例证", ""]
    for book in ["金文", "尚书", "诗经", "周易", "逸周书", "论语", "左传", "国语", "仪礼", "道德经", "孟子", "庄子"]:
        if book not in per_book:
            continue
        lines.append(f"### {book}")
        lines.append("")
        for item in per_book[book][:8]:
            ch = item["chapter"].split("/")[-1] if item["chapter"] else ""
            lines.append(f"- **{ch}**：{item['sentence']}")
        lines.append("")

    OUT.write_text("\n".join(lines), encoding="utf-8")
    JSON_OUT.write_text(json.dumps({"counts": counts, "subject_counts": subj_counts,
                                    "categories": {k: v[:80] for k, v in cat_hits.items()},
                                    "examples": {k: v[:12] for k, v in per_book.items()}},
                                   ensure_ascii=False, indent=2), encoding="utf-8")
    print("books with 我:", len(counts), "total", sum(counts.values()),
          "subject clauses", sum(subj_counts.values()))
    for book in ["金文", "尚书", "诗经", "论语", "左传", "孟子"]:
        print(book, counts.get(book, 0), subj_counts.get(book, 0))


if __name__ == "__main__":
    main()
