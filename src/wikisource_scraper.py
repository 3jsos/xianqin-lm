"""Fetch the pre-Qin & Han canon from Chinese Wikisource (zh.wikisource.org).

ctext.org explicitly forbids scraping and asks researchers to use its paid API,
so this project uses the MediaWiki API of Wikisource (CC BY-SA) for the same
canonical texts, and ships an optional ctext API backend for licensed users.

Raw wikitext is fetched in batches of 50 pages, stripped of templates/refs, and
converted to simplified Chinese so it matches the product's output register.

Output: data/raw/wikisource_preqin_han.jsonl
    {book, category, source, chapters: [{chapter, passages}], chars}
"""

from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

import requests

try:
    import zhconv
except ImportError:  # pragma: no cover
    zhconv = None

API = "https://zh.wikisource.org/w/api.php"
UA = {"User-Agent": "xianqin-lm-research/1.0 (academic corpus build; polite, batched)"}
ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
RAW.mkdir(parents=True, exist_ok=True)

BOOKS = {
    "儒家": [("論語", "论语"), ("孟子", "孟子"), ("禮記", "礼记"), ("荀子", "荀子"), ("孝經", "孝经"),
             ("說苑", "说苑"), ("春秋繁露", "春秋繁露"), ("韓詩外傳", "韩诗外传"), ("大戴禮記", "大戴礼记"),
             ("白虎通", "白虎通德论"), ("新書", "新书"), ("新序", "新序"), ("法言", "扬子法言"),
             ("中論", "中论"), ("孔子家語", "孔子家语"), ("潛夫論", "潜夫论"), ("論衡", "论衡"),
             ("太玄經", "太玄经"), ("風俗通義", "风俗通义"), ("孔叢子", "孔丛子"), ("申鑒", "申鉴"),
             ("忠經", "忠经"), ("素書", "素书"), ("新語", "新语"), ("獨斷", "独断"),
             ("蔡中郎集", "蔡中郎集")],
    "墨家": [("墨子", "墨子")],
    "道家": [("莊子", "庄子"), ("道德經", "道德经"), ("列子", "列子"), ("鶡冠子", "鶡冠子"),
             ("文子", "文子"), ("列仙傳", "列仙传"), ("鬻子", "鬻子"), ("老子河上公章句", "老子河上公章句")],
    "法家": [("韓非子", "韩非子"), ("商君書", "商君书"), ("慎子", "慎子"), ("諫逐客書", "谏逐客书"),
             ("管子", "管子")],
    "名家": [("公孫龍子", "公孙龙子")],
    "兵家": [("孫子兵法", "孙子兵法"), ("吳子", "吴子"), ("六韜", "六韬"), ("司馬法", "司马法"),
             ("尉繚子", "尉缭子"), ("三略", "三略")],
    "算书": [("海島算經", "海岛算经"), ("九章算術", "九章算术"), ("孫子算經", "孙子算经"),
             ("周髀算經", "周髀算经")],
    "杂家": [("淮南子", "淮南子"), ("呂氏春秋", "吕氏春秋"), ("鬼谷子", "鬼谷子"), ("尹文子", "尹文子"),
             ("鄧析子", "邓析子")],
    "史书": [("史記", "史记"), ("春秋左氏傳", "春秋左传"), ("逸周書", "逸周书"), ("國語", "国语"),
             ("晏子春秋", "晏子春秋"), ("吳越春秋", "吴越春秋"), ("越絕書", "越绝书"), ("戰國策", "战国策"),
             ("鹽鐵論", "盐铁论"), ("列女傳", "列女传"), ("春秋穀梁傳", "春秋谷梁传"),
             ("春秋公羊傳", "春秋公羊传"), ("漢書", "汉书"), ("前漢紀", "前汉纪"),
             ("東觀漢記", "东观汉记"), ("後漢書", "后汉书"), ("竹書紀年", "竹书纪年"),
             ("穆天子傳", "穆天子传"), ("古三墳", "古三坟"), ("燕丹子", "燕丹子"),
             ("西京雜記", "西京杂记")],
    "经典文献": [("詩經", "诗经"), ("尚書", "尚书"), ("周易", "周易"), ("周禮", "周礼"), ("楚辭", "楚辞"),
                 ("儀禮", "仪礼"), ("山海經", "山海经"), ("焦氏易林", "焦氏易林"),
                 ("京氏易傳", "京氏易传"), ("詩說", "诗说")],
    "字书": [("說文解字", "说文解字"), ("爾雅", "尔雅"), ("釋名", "释名"), ("方言", "方言"),
             ("急就篇", "急就篇")],
    "医学": [("黃帝內經", "黄帝内经"), ("難經", "难经"), ("傷寒論", "伤寒论"), ("金匱要略", "金匮要略")],
}

SKIP_PAT = re.compile(r"全覽|全览|註疏|注疏|考證|考证|校勘|目錄|目录|索引|凡例|版本|序$")
TEMPLATE = re.compile(r"\{\{[^{}]*\}\}")
TABLE = re.compile(r"\{\|.*?\|\}", re.S)
REF = re.compile(r"<ref[^>]*/>|<ref[^>]*>.*?</ref>", re.S)
COMMENT = re.compile(r"<!--.*?-->", re.S)
TAG = re.compile(r"<[^>]+>")
LINK = re.compile(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]")
MAX_PAGES = 320
BATCH = 50


def api(params: dict) -> dict:
    params = {**params, "format": "json", "formatversion": "2", "maxlag": "5"}
    for attempt in range(6):
        try:
            r = requests.get(API, params=params, headers=UA, timeout=60)
            if r.status_code == 200:
                try:
                    data = r.json()
                except ValueError:
                    time.sleep(4 + attempt * 3)
                    continue
                if "error" in data and data["error"].get("code") == "maxlag":
                    time.sleep(5 + attempt * 2)
                    continue
                return data
            time.sleep(3 + attempt * 3)
        except Exception as exc:  # noqa: BLE001
            sys.stderr.write(f"  api retry {attempt+1}: {exc}\n")
            time.sleep(3 + attempt * 3)
    raise RuntimeError(f"API failed: {params}")


def list_subpages(title: str) -> list[str]:
    out, cont = [], None
    while True:
        p = {"action": "query", "list": "allpages", "apprefix": title + "/",
             "aplimit": "500", "apnamespace": "0"}
        if cont:
            p["apcontinue"] = cont
        data = api(p)
        out += [x["title"] for x in data.get("query", {}).get("allpages", [])]
        cont = data.get("continue", {}).get("apcontinue")
        if not cont or len(out) >= MAX_PAGES * 2:
            break
        time.sleep(0.2)
    return out


def strip_wikitext(s: str) -> str:
    s = COMMENT.sub("", s)
    s = REF.sub("", s)
    s = TABLE.sub("", s)
    for _ in range(6):
        s2 = TEMPLATE.sub("", s)
        if s2 == s:
            break
        s = s2
    s = LINK.sub(r"\1", s)
    s = re.sub(r"^=+.*?=+\s*$", "", s, flags=re.M)
    s = TAG.sub("", s)
    s = s.replace("'''", "").replace("''", "")
    s = re.sub(r"^\s*[|!].*$", "", s, flags=re.M)
    if zhconv is not None:
        s = zhconv.convert(s, "zh-cn")
    return s


def fetch_pages(titles: list[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for i in range(0, len(titles), BATCH):
        part = titles[i:i + BATCH]
        data = api({"action": "query", "prop": "revisions", "rvslots": "main",
                    "rvprop": "content", "titles": "|".join(part), "redirects": "1"})
        for pg in data.get("query", {}).get("pages", []):
            if "missing" in pg or "revisions" not in pg:
                continue
            raw = pg["revisions"][0]["slots"]["main"].get("content", "")
            if raw.startswith("#重定向") or raw.startswith("#REDIRECT"):
                continue
            out[pg["title"]] = raw
        time.sleep(0.25)
    return out


def scrape(title: str, name: str, category: str) -> dict:
    subs = [t for t in list_subpages(title) if not SKIP_PAT.search(t.split("/", 1)[-1])]
    subs = subs[:MAX_PAGES]
    titles = [title] + subs if title not in subs else subs
    raw_pages = fetch_pages(titles)
    chapters, chars = [], 0
    for t in titles:
        raw = raw_pages.get(t)
        if not raw:
            continue
        text = strip_wikitext(raw)
        paras = []
        for ln in text.split("\n"):
            ln = re.sub(r"^[\*\#:;]+\s*", "", ln).strip()
            ln = re.sub(r"\s+", "", ln)
            if len(ln) >= 8 and not re.fullmatch(r"[一二三四五六七八九十百千之第]+", ln):
                paras.append(ln)
        if not paras:
            continue
        chapters.append({"chapter": t, "passages": paras})
        chars += sum(len(p) for p in paras)
    return {"book": name, "ws_title": title, "category": category, "source": "wikisource",
            "chapters": chapters, "chars": chars, "pages": len(titles)}


def main() -> None:
    only = {x.strip() for x in (sys.argv[1].split(",") if len(sys.argv) > 1 else []) if x.strip()}
    out = RAW / "wikisource_preqin_han.jsonl"
    done = set()
    if out.exists():
        for line in out.read_text(encoding="utf-8").splitlines():
            if line.strip():
                done.add(json.loads(line)["book"])
        print(f"resume: {len(done)} books already present")
    t0 = time.time()
    with out.open("a", encoding="utf-8") as fh:
        for cat, books in BOOKS.items():
            for title, name in books:
                if name in done or (only and name not in only):
                    continue
                try:
                    rec = scrape(title, name, cat)
                except Exception as exc:  # noqa: BLE001
                    print(f"!! {name}: {exc}")
                    continue
                if not rec["chapters"]:
                    print(f"!! {name}: no text")
                    continue
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
                fh.flush()
                print(f"{name:<8} {cat:<4} pages={rec['pages']:<4} chapters={len(rec['chapters']):<4} chars={rec['chars']:,}")
    print(f"elapsed {(time.time()-t0)/60:.1f} min -> {out}")


if __name__ == "__main__":
    main()
