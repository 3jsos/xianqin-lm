"""Turn scraped texts into a clean, era-tagged, split corpus (v2).

Two raw inputs are merged:
  data/raw/wikisource_preqin_han.jsonl  (92 received-text books)
  data/raw/archaic.jsonl                (金文 / 清华简 / 睡虎地 / 郭店)

Every passage carries an era and an era weight used by the CPT sampler:
西周 6.0 > 春秋 3.0 > 战国 1.8 > 秦汉 1.0
"""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
CLEAN = ROOT / "data" / "clean"
CLEAN.mkdir(parents=True, exist_ok=True)
(CLEAN / "books").mkdir(exist_ok=True)

CJK = re.compile(r"[\u3400-\u4DBF\u4E00-\u9FFF]")
# characters that render as tofu or are transcription placeholders
JUNK_CHARS = re.compile(r"[\u25A1\u25A0\uFFFD\uE000-\uF8FF\u2E80-\u2EFF\u2F00-\u2FDF\u31C0-\u31EF]")
HEADING = re.compile(r"^(第[一二三四五六七八九十百]+[章节篇卷]|[上下中]篇|卷[一二三四五六七八九十百]+|卷之[一二三四五六七八九十]+)$")
VERSE = re.compile(r"^[一二三四五六七八九十百千]+之[一二三四五六七八九十百千]+$")
PAREN = re.compile(r"[（(][^（）()]{0,60}[）)]")
NOISE = re.compile(r"(一作[^，。；]{1,6}|一無[^，。；]{1,6}字|一本[^，。；]{1,6}|衍文|疑脫|當作[^，。；]{1,6})")

ERA_WEIGHT = {"西周": 6.0, "春秋": 3.0, "战国": 1.8, "秦": 1.0, "秦汉": 1.0, "汉初": 1.0}

ERAS = {
    "西周": ["金文", "尚书", "诗经", "周易", "逸周书"],
    "春秋": ["论语", "春秋左传", "国语", "仪礼", "道德经", "孙子兵法", "晏子春秋", "说文解字"],
    "战国": ["孟子", "荀子", "礼记", "大戴礼记", "庄子", "列子", "文子", "鹖冠子", "韩非子",
             "商君书", "管子", "墨子", "公孙龙子", "尹文子", "邓析子", "鬼谷子", "战国策",
             "楚辞", "周礼", "尔雅", "山海经", "穆天子传", "竹书纪年", "尉缭子", "六韬",
             "司马法", "吴子", "三略", "黄帝内经", "清华简", "郭店楚简", "诗说", "释名"],
    "秦": ["睡虎地秦简", "吕氏春秋"],
    "秦汉": ["史记", "汉书", "后汉书", "前汉纪", "东观汉记", "淮南子", "论衡", "说苑", "新序",
             "新书", "春秋繁露", "韩诗外传", "白虎通德论", "潜夫论", "风俗通义", "孔丛子",
             "申鉴", "忠经", "素书", "新语", "独断", "蔡中郎集", "盐铁论", "列女传",
             "吴越春秋", "越绝书", "西京杂记", "燕丹子", "古三坟", "太玄经", "扬子法言",
             "中论", "孔子家语", "马王堆帛书", "难经", "伤寒论", "金匮要略", "方言",
             "急就篇", "九章算术", "海岛算经", "孙子算经", "周髀算经", "焦氏易林",
             "京氏易传", "列仙传", "鬻子", "老子河上公章句", "孝经"],
}
BOOK_ERA = {b: era for era, books in ERAS.items() for b in books}

EXCLUDE_CPT = {"说文解字", "释名", "方言", "尔雅", "急就篇", "九章算术", "海岛算经",
               "孙子算经", "周髀算经", "焦氏易林", "京氏易传", "太玄经"}


def clean_text(s: str) -> str:
    s = JUNK_CHARS.sub("", s)
    s = s.replace("\u3000", "").replace("\xa0", "")
    s = re.sub(r"<[^>]+>", "", s)
    s = re.sub(r"\[\[[^\]]*\|([^\]]*)\]\]", r"\1", s)
    s = s.replace("[[", "").replace("]]", "")
    # wiki templates ({{*|...}}, nested) and conversion markers -{...}-
    for _ in range(6):
        s2 = re.sub(r"\{\{[^{}]*\}\}", "", s)
        if s2 == s:
            break
        s = s2
    s = re.sub(r"-\{([^{}]*)\}-", r"\1", s)
    s = s.replace("{{", "").replace("}}", "").replace("-{", "").replace("}-", "").replace("*|", "")
    s = PAREN.sub("", s)
    s = NOISE.sub("", s)
    s = re.sub(r"\s+", "", s)
    for junk in ("註疏", "注疏", "编辑", "編輯", "维基百科", "維基百科", "姊妹计划", "姊妹計劃"):
        s = s.replace(junk, "")
    return s.strip()


def is_good(s: str, min_chars: int = 10) -> bool:
    if len(s) < min_chars:
        return False
    cjk = len(CJK.findall(s))
    if cjk < len(s) * 0.55:
        return False
    if HEADING.match(s) or VERSE.match(s):
        return False
    if s.count("参见") or s.count("參見") or s.count("维基") or s.count("維基"):
        return False
    if sum(ch.isascii() for ch in s) > len(s) * 0.2:
        return False
    return True


def load(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def main() -> None:
    books = load(RAW / "wikisource_preqin_han.jsonl") + load(RAW / "archaic.jsonl")
    seen: set[str] = set()
    records = []
    per_book = defaultdict(lambda: {"chars": 0, "passages": 0, "chapters": 0})
    by_era = Counter()

    for b in books:
        era = b.get("era") or BOOK_ERA.get(b["book"], "秦汉")
        weight = ERA_WEIGHT[era]
        for ch in b["chapters"]:
            buf = []
            for p in ch["passages"]:
                t = clean_text(p)
                if not is_good(t):
                    continue
                key = t[:60]
                if key in seen:
                    continue
                seen.add(key)
                buf.append(t)
                records.append({
                    "book": b["book"], "category": b["category"], "era": era,
                    "era_weight": weight, "chapter": ch.get("chapter", ""),
                    "text": t, "chars": len(t), "cpt": b["book"] not in EXCLUDE_CPT,
                })
                per_book[b["book"]]["chars"] += len(t)
                per_book[b["book"]]["passages"] += 1
                by_era[era] += len(t)
            if buf:
                per_book[b["book"]]["chapters"] += 1
                safe = re.sub(r"[^\w\u4e00-\u9fff]+", "_", b["book"])
                with (CLEAN / "books" / f"{safe}.txt").open("a", encoding="utf-8") as fh:
                    title = ch.get("chapter") or ""
                    if title:
                        fh.write(f"\n## {title}\n")
                    fh.write("\n".join(buf) + "\n")

    with (CLEAN / "passages.jsonl").open("w", encoding="utf-8") as fh:
        for r in records:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")

    names = sorted(per_book, key=lambda k: -per_book[k]["chars"])
    wanted_val = ["论衡", "列子", "说苑"]
    val = [n for n in wanted_val if n in per_book]
    test = [n for n in ["越绝书", "吴越春秋"] if n in per_book][:1]
    train = [n for n in names if n not in val and n not in test]
    splits = {"train": train, "val": val, "test": test}
    (CLEAN / "splits.json").write_text(json.dumps(splits, ensure_ascii=False, indent=2), encoding="utf-8")

    chars = sum(r["chars"] for r in records)
    cpt_chars = sum(r["chars"] for r in records if r["cpt"])
    weighted = sum(r["chars"] * r["era_weight"] for r in records if r["cpt"])
    stats = {
        "books": len(per_book), "passages": len(records), "chars": chars,
        "cpt_chars": cpt_chars, "weighted_cpt_chars": int(weighted),
        "by_era": by_era.most_common(),
        "by_era_weighted": {e: int(by_era[e] * ERA_WEIGHT[e]) for e in by_era},
        "by_category": Counter({}).most_common(),
        "by_book": sorted(((k, v["chars"], v["passages"]) for k, v in per_book.items()), key=lambda x: -x[1]),
        "splits": {k: {"books": len(v), "chars": sum(per_book[b]["chars"] for b in v)} for k, v in splits.items()},
        "era_weight": ERA_WEIGHT,
    }
    (CLEAN / "stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: stats[k] for k in ("books", "passages", "chars", "cpt_chars", "weighted_cpt_chars")},
                     ensure_ascii=False, indent=2))
    print("by era:", stats["by_era"])
    print("weighted:", stats["by_era_weighted"])
    print("splits:", stats["splits"])


if __name__ == "__main__":
    main()
