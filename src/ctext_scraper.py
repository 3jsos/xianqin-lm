"""Scrape pre-Qin / Han prose from ctext.org into a clean JSONL corpus.

Design notes
------------
* ctext.org serves simplified text at ``/<book>/zhs`` and puts every passage in
  ``<td class="ctext">`` cells; the English parallel column uses ``td.etext``
  and is ignored.  ``<td class="ctext opt">`` holds only the section label.
* Book pages are tables of contents; chapter pages can themselves contain
  sub-chapters, so we crawl breadth-first inside a single book prefix.
* Be polite: one request at a time, >=1.2 s apart, persistent on-disk cache so
  re-runs never hit the network twice.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import re
import sys
import time
from collections import deque
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

BASE = "https://ctext.org/"
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36 "
    "ctext-corpus-research/1.0 (academic corpus building; low rate)"
)
ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "data" / "cache" / "ctext"
RAW = ROOT / "data" / "raw"
CACHE.mkdir(parents=True, exist_ok=True)
RAW.mkdir(parents=True, exist_ok=True)

CATEGORY_NAMES = {"儒家", "墨家", "道家", "法家", "名家", "兵家", "算书",
                  "杂家", "史书", "经典文献", "字书", "医学", "出土文献"}

_BOOK_A = re.compile(r"<a[^>]+class=\"menuitem\"[^>]+href=\"([^\"/]+)/zhs\"[^>]*>([^<]+)</a>")


class PoliteFetcher:
    def __init__(self, delay: float = 1.2, timeout: int = 40):
        self.delay = delay
        self.timeout = timeout
        self.s = requests.Session()
        self.s.headers.update({"User-Agent": UA, "Accept-Language": "zh-CN,zh;q=0.9"})
        self.last = 0.0
        self.n_hits = 0
        self.n_cache = 0

    def get(self, url: str) -> str:
        key = hashlib.sha1(url.encode()).hexdigest()[:20]
        path = CACHE / f"{key}.html"
        if path.exists() and path.stat().st_size > 500:
            self.n_cache += 1
            return path.read_text(encoding="utf-8", errors="replace")
        for attempt in range(4):
            wait = self.delay - (time.time() - self.last)
            if wait > 0:
                time.sleep(wait)
            try:
                r = self.s.get(url, timeout=self.timeout)
                self.last = time.time()
                if r.status_code == 200 and len(r.content) > 200:
                    r.encoding = "utf-8"
                    path.write_text(r.text, encoding="utf-8")
                    self.n_hits += 1
                    return r.text
                if r.status_code in (404, 403, 410):
                    raise RuntimeError(f"HTTP {r.status_code}")
            except Exception as exc:  # noqa: BLE001
                if attempt == 3:
                    raise
                sys.stderr.write(f"  retry {attempt+1} {url}: {exc}\n")
                time.sleep(2 + random.random() * 3)
        raise RuntimeError("unreachable")


def norm_url(href: str) -> str:
    return urljoin(BASE, href)


def book_registry(index_html: str) -> list[tuple[str, str, str]]:
    """Return (category, slug, name) parsed from the collection index menu."""
    start = index_html.find("pre-qin-and-han/zhs")
    end = index_html.find("wei-jin-and-nan-bei-dynasties")
    block = index_html[start:end] if start >= 0 and end > start else index_html
    out, seen, cat = [], set(), "其他"
    for m in _BOOK_A.finditer(block):
        slug, name = m.group(1).strip(), re.sub(r"\s+", "", m.group(2))
        if slug in seen:
            continue
        if name in CATEGORY_NAMES:
            cat = name
            seen.add(slug)
            continue
        seen.add(slug)
        out.append((cat, slug, name))
    return out


def page_title(soup: BeautifulSoup) -> str:
    for sel in ("div.subtitle", "h1", "h2"):
        el = soup.select_one(sel)
        if el and el.get_text(strip=True):
            return el.get_text(strip=True)
    return ""


def extract_passages(html: str) -> list[str]:
    soup = BeautifulSoup(html, "lxml")
    out: list[str] = []
    for td in soup.select("td.ctext"):
        classes = td.get("class") or []
        if "opt" in classes:
            continue
        for junk in td.select("div[id^=comm], script, style, sup"):
            junk.decompose()
        txt = td.get_text("", strip=True)
        txt = txt.replace("\u3000", " ").strip()
        if txt and txt not in out:
            out.append(txt)
    return out


def chapter_links(html: str, book_url: str) -> list[str]:
    soup = BeautifulSoup(html, "lxml")
    base = urlparse(book_url)
    prefix = base.path.rsplit("/", 1)[0] + "/"
    seen, out = set(), []
    for a in soup.select("a[href]"):
        href = a["href"].split("?")[0]
        if not href.endswith("/zhs") or href.startswith(("http", "//", "#")):
            continue
        url = norm_url(urljoin(book_url, href))
        if urlparse(url).path.startswith(prefix) and url not in seen:
            seen.add(url)
            out.append(url)
    return out


def scrape_book(f: PoliteFetcher, slug: str, name: str, category: str,
                max_pages: int = 600, log=print) -> dict:
    start = f"https://ctext.org/{slug}/zhs"
    q = deque([(start, 0)])
    seen: set[str] = set()
    chapters: list[dict] = []
    while q and len(seen) < max_pages:
        url, depth = q.popleft()
        if url in seen:
            continue
        seen.add(url)
        try:
            html = f.get(url)
        except Exception as exc:  # noqa: BLE001
            log(f"  !! {url} {exc}")
            continue
        title = page_title(BeautifulSoup(html, "lxml"))
        passages = extract_passages(html)
        if passages:
            # drop pure navigation/heading noise
            passages = [p for p in passages if len(p) >= 2 and not p.startswith(("上一篇", "下一篇"))]
            if passages:
                chapters.append({"chapter": title, "url": url, "passages": passages})
        if depth < 4:
            for link in chapter_links(html, start):
                if link not in seen:
                    q.append((link, depth + 1))
        if len(seen) % 20 == 0:
            log(f"  {name}: {len(seen)} pages, {len(chapters)} chapters, queue {len(q)}")
    return {
        "slug": slug,
        "book": name,
        "category": category,
        "chapters": chapters,
        "pages_fetched": len(seen),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--delay", type=float, default=1.2)
    ap.add_argument("--max-pages", type=int, default=600)
    ap.add_argument("--only", default="", help="comma separated slugs")
    ap.add_argument("--skip", default="", help="comma separated slugs")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    f = PoliteFetcher(delay=args.delay)
    index_html = f.get("https://ctext.org/pre-qin-and-han/zhs")
    registry = book_registry(index_html)

    only = {s.strip() for s in args.only.split(",") if s.strip()}
    skip = {s.strip() for s in args.skip.split(",") if s.strip()}
    todo = [r for r in registry if (not only or r[1] in only) and r[1] not in skip]
    print(f"books to scrape: {len(todo)} (index exposes {len(registry)} books)")

    out_path = Path(args.out) if args.out else RAW / "ctext_preqin_han.jsonl"
    t0 = time.time()
    with out_path.open("a", encoding="utf-8") as fh:
        for i, (cat, slug, name) in enumerate(todo, 1):
            print(f"[{i}/{len(todo)}] {cat} {name} ({slug})")
            rec = scrape_book(f, slug, name, cat, max_pages=args.max_pages)
            rec["scraped_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            fh.flush()
            chars = sum(len(p) for c in rec["chapters"] for p in c["passages"])
            print(f"    -> {rec['pages_fetched']} pages, {len(rec['chapters'])} chapters, {chars} chars")
    print(f"done in {(time.time()-t0)/60:.1f} min; net={f.n_hits} cache={f.n_cache}")


if __name__ == "__main__":
    main()
