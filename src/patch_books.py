"""Patch thin/missing books with the right Wikisource titles."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from wikisource_scraper import RAW, scrape  # noqa: E402

FIXES = [
    ("道德經 (王弼本)", "道德经", "道家"),
    ("今文孝經", "孝经", "儒家"),
    # 史記/卷001 等是版本目錄的轉寫頁，白文在點校本下
    ("史記 (維基文庫點校本)", "史记", "史书"),
]

p = RAW / "wikisource_preqin_han.jsonl"
rows = [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]
by_book = {r["book"]: r for r in rows}
for title, name, cat in FIXES:
    try:
        rec = scrape(title, name, cat)
        print(name, rec["pages"], rec["chars"])
        if rec["chars"] > by_book.get(name, {}).get("chars", 0):
            by_book[name] = rec
    except Exception as exc:  # noqa: BLE001
        print("!!", name, exc)

with p.open("w", encoding="utf-8") as fh:
    for r in by_book.values():
        fh.write(json.dumps(r, ensure_ascii=False) + "\n")
print("books", len(by_book), "chars", sum(r["chars"] for r in by_book.values()))
