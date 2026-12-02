"""辞气/文体与修辞手段的语料统计。

统计三类标记（每万字）：
  引经  《诗》云、诗曰、书曰、易曰、子曰、故曰、语曰
  比喻  譬、譬如、譬犹、譬之、犹/猶、若……然
  论辩  何也、何以、安在、孰与、虽然、然而、且夫、今夫
并按“文体”分组（训诰/谏诤/论辩/寓言/诗体/史叙），输出 JSON + Markdown。
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLEAN = ROOT / "data" / "clean"
OUT = ROOT / "data" / "clean" / "rhetoric_stats.json"
MD = ROOT / "reports" / "rhetoric_stats.md"

CITE = {
    "诗云/诗曰": r"(诗|詩)(云|曰)",
    "书曰/书云": r"(书|書)(曰|云)",
    "易曰": r"(易)(曰|云)",
    "子曰": r"子曰",
    "故曰": r"故曰",
    "语曰": r"语曰|語曰",
}
SIMILE = {
    "譬": r"譬",
    "譬如/譬犹/譬之": r"譬(如|犹|猶|之)",
    "犹/猶": r"[犹猶]",
    "若……然": r"若[^。！？]{1,20}然",
}
DEBATE = {
    "何也/何以": r"何(也|以)",
    "安在/安能": r"安(在|能)",
    "孰与": r"孰与",
    "且夫/今夫": r"(且夫|今夫)",
    "然而/虽然": r"(然而|虽然|雖然)",
}
GENRE = {
    "尚书": "训诰", "逸周书": "训诰", "金文": "铭文",
    "左传": "谏诤", "春秋左传": "谏诤", "国语": "谏诤", "战国策": "谏诤", "晏子春秋": "谏诤",
    "论语": "论辩", "孟子": "论辩", "荀子": "论辩", "韩非子": "论辩", "墨子": "论辩",
    "庄子": "寓言", "列子": "寓言", "吕氏春秋": "寓言", "淮南子": "寓言",
    "诗经": "诗体", "楚辞": "诗体",
    "史记": "史叙", "汉书": "史叙", "后汉书": "史叙",
}


def rate(text: str, pat: str) -> float:
    return len(re.findall(pat, text)) / max(1, len(text)) * 10000


def main() -> None:
    rows = [json.loads(l) for l in (CLEAN / "passages.jsonl").read_text(encoding="utf-8").splitlines()]
    text_by_book: dict[str, list[str]] = defaultdict(list)
    era_of = {}
    for r in rows:
        text_by_book[r["book"]].append(r["text"])
        era_of[r["book"]] = r["era"]

    book_stats = {}
    for book, texts in text_by_book.items():
        t = "".join(texts)
        if len(t) < 3000:
            continue
        book_stats[book] = {
            "chars": len(t),
            "genre": GENRE.get(book, "其他"),
            "cite": {k: round(rate(t, p), 2) for k, p in CITE.items()},
            "simile": {k: round(rate(t, p), 2) for k, p in SIMILE.items()},
            "debate": {k: round(rate(t, p), 2) for k, p in DEBATE.items()},
            "cite_total": round(sum(rate(t, p) for p in CITE.values()), 2),
            "simile_total": round(sum(rate(t, p) for p in SIMILE.values()), 2),
            "debate_total": round(sum(rate(t, p) for p in DEBATE.values()), 2),
        }

    by_genre = defaultdict(lambda: {"chars": 0, "cite": 0.0, "simile": 0.0, "debate": 0.0, "books": []})
    for book, s in book_stats.items():
        g = by_genre[s["genre"]]
        g["chars"] += s["chars"]
        g["books"].append(book)
        for key in ("cite_total", "simile_total", "debate_total"):
            g[key] = g.get(key, 0.0) + s[key] * s["chars"]
    for g in by_genre.values():
        for key in ("cite", "simile", "debate"):
            g[key] = round(g[key + "_total"] / max(1, g["chars"]), 2)
            del g[key + "_total"]

    OUT.write_text(json.dumps({"by_book": book_stats, "by_genre": by_genre}, ensure_ascii=False, indent=2),
                   encoding="utf-8")

    order = ["训诰", "铭文", "谏诤", "论辩", "寓言", "诗体", "史叙", "其他"]
    lines = ["# 辞气·文体·修辞统计（每万字）", "",
             "| 文体 | 字数 | 引经 | 比喻 | 论辩 | 代表书 |",
             "| --- | --- | --- | --- | --- | --- |"]
    for g in order:
        if g not in by_genre:
            continue
        s = by_genre[g]
        lines.append(f"| {g} | {s['chars']:,} | {s['cite']} | {s['simile']} | {s['debate']} | "
                     f"{'、'.join(s['books'][:4])} |")
    lines += ["", "## 分书（引经 / 比喻 / 论辩，每万字）", "",
              "| 书 | 文体 | 引经 | 比喻 | 论辩 |", "| --- | --- | --- | --- | --- |"]
    for book in sorted(book_stats, key=lambda b: -book_stats[b]["cite_total"])[:30]:
        s = book_stats[book]
        lines.append(f"| {book} | {s['genre']} | {s['cite_total']} | {s['simile_total']} | {s['debate_total']} |")
    MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("genres", {g: (by_genre[g]["cite"], by_genre[g]["simile"], by_genre[g]["debate"]) for g in by_genre})
    top = sorted(book_stats, key=lambda b: -book_stats[b]["cite_total"])[:8]
    print("top cite", [(b, book_stats[b]["cite_total"]) for b in top])


if __name__ == "__main__":
    main()
