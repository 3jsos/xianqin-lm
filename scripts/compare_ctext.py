"""Compare the small ctext sample against the Wikisource corpus.

Fidelity = share of ctext character 5-grams that also occur in the matching
Wikisource book (after punctuation stripping).
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import zhconv

ROOT = Path(__file__).resolve().parents[1]
CLEAN = ROOT / "data" / "clean"

PUNCT = re.compile(r"[，。！？；：「」『』（）《》、·—…,.!?;:\"'()\[\] ]")


def grams(text: str, n: int = 5) -> set[str]:
    t = PUNCT.sub("", zhconv.convert(text, "zh-cn"))
    return {t[i:i + n] for i in range(len(t) - n + 1)}


def main() -> None:
    rows = [json.loads(l) for l in (ROOT / "data/raw/ctext_sample.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    corpus: dict[str, list[str]] = {}
    for line in (CLEAN / "passages.jsonl").read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        corpus.setdefault(r["book"], []).append(r["text"])
    by_book: dict[str, list[str]] = {}
    for r in rows:
        by_book.setdefault(r["book"], []).extend(r["passages"])

    total_c = total_hit = 0
    for book, passages in by_book.items():
        if book not in corpus:
            print(f"{book}: not in corpus")
            continue
        cg = grams("".join(passages))
        wg = grams("".join(corpus.get(book, [])))
        hit = len(cg & wg)
        total_c += len(cg)
        total_hit += hit
        print(f"{book:6s} ctext 5-grams {len(cg):6d}  matched {hit:6d}  fidelity {hit/max(1,len(cg)):.2%}")
    print(f"overall fidelity {total_hit/max(1,total_c):.2%} ({total_hit}/{total_c})")


if __name__ == "__main__":
    main()
