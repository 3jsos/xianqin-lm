"""Very small, deliberately slow sample from ctext.org.

Purpose: check fidelity against the Wikisource corpus and keep a ctext-sourced
gold subset. NOT a bulk crawl.

* hard budget: 6 tables of contents + 4 chapters each = 30 requests
* 7 s +/- 2 s between requests, single connection
* abort immediately on any challenge/block page -- no retries, no evasion
"""

from __future__ import annotations

import json
import random
import sys
import time
from pathlib import Path

import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "raw" / "ctext_sample.jsonl"
STATUS = ROOT / "data" / "raw" / "ctext_sample_status.json"
BASE = "https://ctext.org"
BOOKS = [
    ("analects", "论语"),
    ("mengzi", "孟子"),
    ("zhouli", "周礼"),
    ("liji", "礼记"),
    ("zuozhuan", "春秋左传"),
    ("shiji", "史记"),
]
BLOCK_MARKERS = ("Checking the security", "Access unavailable", "web scraping", "Cloudflare")


def fetch(sess: requests.Session, url: str) -> str | None:
    time.sleep(7 + random.random() * 2)
    try:
        r = sess.get(url, timeout=40)
    except Exception as exc:  # noqa: BLE001
        return None
    if r.status_code != 200:
        print(f"  status {r.status_code} {url}", flush=True)
        return None
    r.encoding = "utf-8"
    if any(m in r.text[:6000] for m in BLOCK_MARKERS):
        print("  BLOCKED", url, flush=True)
        return ""
    return r.text


def main() -> None:
    sess = requests.Session()
    sess.headers.update({
        "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                       "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"),
        "Accept-Language": "zh-CN,zh;q=0.9",
        "Referer": "https://ctext.org/pre-qin-and-han/zhs",
    })
    records, requests_made = [], 0
    for slug, name in BOOKS:
        toc_url = f"{BASE}/{slug}/zhs"
        html = fetch(sess, toc_url)
        requests_made += 1
        if html == "":
            STATUS.write_text(json.dumps({"blocked_at": toc_url, "requests": requests_made},
                                         ensure_ascii=False), encoding="utf-8")
            print("aborted: blocked at", toc_url)
            break
        if not html:
            continue
        soup = BeautifulSoup(html, "lxml")
        chapters = []
        for a in soup.select("a[href]"):
            href = a["href"].split("?")[0]
            if href.startswith(f"{slug}/") and href.endswith("/zhs"):
                chapters.append(f"{BASE}/{href}")
        chapters = list(dict.fromkeys(chapters))[:4]
        print(f"{name}: {len(chapters)} chapters", flush=True)
        for ch in chapters:
            page = fetch(sess, ch)
            requests_made += 1
            if page == "":
                STATUS.write_text(json.dumps({"blocked_at": ch, "requests": requests_made},
                                             ensure_ascii=False), encoding="utf-8")
                print("aborted: blocked at", ch)
                OUT.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records),
                               encoding="utf-8")
                sys.exit(2)
            if not page:
                continue
            ps = BeautifulSoup(page, "lxml")
            passages = []
            for td in ps.select("td.ctext"):
                if "opt" in (td.get("class") or []):
                    continue
                for junk in td.select("div[id^=comm], script, style, sup"):
                    junk.decompose()
                t = td.get_text("", strip=True)
                if len(t) >= 8:
                    passages.append(t)
            records.append({"book": name, "source": "ctext", "url": ch, "passages": passages})
            print(f"  ok {ch} {len(passages)} paras", flush=True)
    OUT.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records), encoding="utf-8")
    STATUS.write_text(json.dumps({"done": True, "requests": requests_made}, ensure_ascii=False),
                      encoding="utf-8")
    print(f"done: {len(records)} chapters, {requests_made} requests")


if __name__ == "__main__":
    main()
