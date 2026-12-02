"""Add high-value archaic sources: bronze inscriptions, bamboo slips, silk texts.

Sources on zh.wikisource:
  Category:金文 (22 inscriptions, mostly Western Zhou)
  清華大學藏戰國竹簡 (Warring States bamboo slips)
  睡虎地秦簡 (Qin legal/administrative slips)
  郭店楚墓竹簡 (Warring States bamboo slips, single page)
  馬王堆帛書 (Han silk texts; follows the version links)

Output: data/raw/archaic.jsonl  {book, category, era, chapters, chars}
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import requests  # noqa: E402

from wikisource_scraper import RAW, api, fetch_pages, list_subpages, strip_wikitext  # noqa: E402

UA = {"User-Agent": "xianqin-lm-research/1.0 (academic corpus build)"}
SKIP = re.compile(r"全覽|目錄|凡例|說明|參考|注釋|註釋|譯文")


def collect(title: str, name: str, era: str, category: str, max_pages: int = 80) -> dict:
    subs = [t for t in list_subpages(title) if not SKIP.search(t.split("/", 1)[-1])][:max_pages]
    titles = [title] + subs if title not in subs else subs
    pages = fetch_pages(titles)
    chapters, chars = [], 0
    for t in titles:
        raw = pages.get(t)
        if not raw:
            continue
        text = strip_wikitext(raw)
        paras = []
        for ln in text.split("\n"):
            ln = re.sub(r"^[\*\#:;]+\s*", "", ln).strip()
            ln = re.sub(r"\s+", "", ln)
            if len(ln) >= 6:
                paras.append(ln)
        if paras:
            chapters.append({"chapter": t, "passages": paras})
            chars += sum(len(p) for p in paras)
    return {"book": name, "category": category, "era": era, "source": "wikisource",
            "chapters": chapters, "chars": chars, "pages": len(titles)}


def category_pages(cat: str) -> list[str]:
    r = api({"action": "query", "list": "categorymembers", "cmtitle": cat, "cmlimit": "100"})
    return [x["title"] for x in r["query"]["categorymembers"]]


def links_of(title: str) -> list[str]:
    r = api({"action": "query", "prop": "links", "titles": title, "pllimit": "100",
             "plnamespace": "0"})
    pages = r["query"]["pages"]
    return pages[0].get("links", []) if pages else []


def main() -> None:
    out = []
    # 1) bronze inscriptions, one pseudo-book so they get their own era weight
    inscriptions = category_pages("Category:金文")
    chapters, chars = [], 0
    pages = fetch_pages(inscriptions)
    for t in inscriptions:
        raw = pages.get(t)
        if not raw:
            continue
        text = strip_wikitext(raw)
        paras = [re.sub(r"\s+", "", ln) for ln in text.split("\n")]
        paras = [p for p in paras if len(p) >= 6]
        if paras:
            chapters.append({"chapter": t, "passages": paras})
            chars += sum(len(p) for p in paras)
    old = [c["chapter"] for c in chapters]
    out.append({"book": "金文", "category": "出土文献", "era": "西周", "source": "wikisource",
                "chapters": chapters, "chars": chars, "pages": len(inscriptions)})
    print(f"金文 {len(chapters)} 篇 {chars} 字")

    # 2) bamboo / silk corpora
    specs = [
        ("清華大學藏戰國竹簡", "清华简", "战国", "出土文献"),
        ("睡虎地秦簡", "睡虎地秦简", "秦", "出土文献"),
        ("郭店楚墓竹簡", "郭店楚简", "战国", "出土文献"),
    ]
    for title, name, era, cat in specs:
        rec = collect(title, name, era, cat)
        print(f"{name} {len(rec['chapters'])} 章 {rec['chars']} 字")
        out.append(rec)

    # 3) Mawangdui silk Laozi (follow the version links on the disambiguation page)
    try:
        links = links_of("馬王堆帛書")
        targets = [l["title"] for l in links if "老子" in l["title"] or "帛書" in l["title"]]
        if targets:
            rec = collect(targets[0], "马王堆帛书", "汉初", "出土文献")
            print(f"马王堆 {targets[0]} {rec['chars']} 字")
            out.append(rec)
    except Exception as exc:  # noqa: BLE001
        print("!! 马王堆 skipped:", exc)

    path = RAW / "archaic.jsonl"
    with path.open("w", encoding="utf-8") as fh:
        for r in out:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    print("wrote", path, "books", len(out), "chars", sum(r["chars"] for r in out))


if __name__ == "__main__":
    main()
