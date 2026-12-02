"""Build a quotable 周礼 passage bank, tagged by topic.

Paragraphs of 12–80 characters that mention ritual/governance keywords are kept;
each gets topic tags so the server can pick a line that matches the argument.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "data" / "clean" / "books" / "周礼.txt"
OUT = ROOT / "data" / "lexicon" / "zhouli_quotes.json"

TOPICS = {
    "祭祀": ["祀", "祭", "上帝", "鬼神", "社稷", "宗庙", "禋", "烝", "尝"],
    "朝聘": ["朝", "聘", "觐", "会同", "诸侯", "宾", "客"],
    "丧服": ["丧", "服", "衰", "绖", "葬", "哭", "吊"],
    "田猎": ["田", "狩", "猎", "苗", "蒐", "狝"],
    "刑罚": ["刑", "罚", "罪", "狱", "讼", "辟", "戮"],
    "赋税": ["赋", "贡", "税", "征", "役", "粟", "财"],
    "食饮": ["食", "饮", "酒", "膳", "羞", "鼎", "俎", "豆", "笾"],
    "衣服": ["衣", "服", "冕", "弁", "冠", "带", "屦", "裳"],
    "车旗": ["车", "旗", "旌", "旃", "辂", "乘", "马"],
    "都邑": ["都", "邑", "城", "郭", "里", "巷", "市"],
    "乐舞": ["乐", "舞", "钟", "鼓", "磬", "笙", "歌"],
    "职官": ["官", "职", "掌", "治", "政", "令", "吏", "司徒", "司马", "司空"],
    "礼器": ["玉", "圭", "璧", "琮", "璋", "爵", "彝", "尊"],
    "婚姻": ["婚", "嫁", "娶", "媒", "妻", "妇"],
    "宾客": ["宾", "客", "燕", "飨", "饯", "劳"],
    "军旅": ["军", "师", "旅", "兵", "甲", "卒", "战"],
    "学校": ["学", "教", "师", "射", "乡"],
    "礼义": ["礼", "义", "信", "敬", "让", "和", "中", "德"],
}

KEYWORDS = {w for ws in TOPICS.values() for w in ws}
GOOD = re.compile(r"[，。；：]")
BAD = re.compile(r"[0-9０-９]|尺|寸|分|升|斗|斛|里|步|乘|人$")
# official-staff lists (「某氏：下士一人；徒四人」) are not quotable prose
STAFF = re.compile(r"(上士|中士|下士|府|史|胥|徒|工|人；|人。)")


def main() -> None:
    text = SRC.read_text(encoding="utf-8")
    chapter = ""
    rows = []
    seen = set()
    for line in text.splitlines():
        raw = line.strip()
        if not raw:
            continue
        if raw.startswith("##"):
            chapter = raw[2:].strip().replace("周禮/", "").replace("周礼/", "")
            continue
        # both whole paragraphs and their clauses are quotable
        parts = [raw] + [x.strip() for x in re.split(r"[。；：，]", raw)]
        for line in parts:
            if not (8 <= len(line) <= 42):
                continue
            if BAD.search(line) and len(line) < 18:
                continue
            if "：" in line:
                continue
            if not any(k in line for k in KEYWORDS):
                continue
            if line in seen:
                continue
            seen.add(line)
            topics = [t for t, ws in TOPICS.items() if any(w in line for w in ws)]
            if not topics:
                continue
            rows.append({"chapter": chapter, "text": line, "topics": topics,
                         "score": 3 if GOOD.search(line) else 1})
    rows.sort(key=lambda r: (-r["score"], len(r["text"])))
    OUT.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(rows)} quotes -> {OUT}")
    for r in rows[:5]:
        print(" ", r["chapter"], r["text"][:40])


if __name__ == "__main__":
    main()
