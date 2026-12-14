"""Pick a short 三礼 line for a topic, then weave it into the argument.

The index (data/lexicon/topic_index.json) maps ~90 life/work topics to 4–12
character phrases cut from 周礼/仪礼/礼记, with curated lines first.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INDEX_PATH = ROOT / "data" / "lexicon" / "topic_index.json"
_INDEX: dict = {}
SISHU_PATH = ROOT / "data" / "lexicon" / "sishu_quotes.json"
SISHU: list = []
if SISHU_PATH.exists():
    SISHU = json.loads(SISHU_PATH.read_text(encoding="utf-8"))
if INDEX_PATH.exists():
    _INDEX = json.loads(INDEX_PATH.read_text(encoding="utf-8"))

GLOSS = {
    "加班": "言尽职而不怨也",
    "请假": "言进退有时也",
    "拒绝": "言分不可逾也",
    "边界": "言取与有守也",
    "承诺": "言约信有守也",
    "失信": "言言必信也",
    "会议": "言记载有法也",
    "记录": "言记载有法也",
    "同事": "言称人而过己也",
    "下属": "言体下而报礼也",
    "合作": "言敬让而不争也",
    "合同": "言约信有守也",
    "客户": "言宾主有礼也",
    "服务": "言待人有礼也",
    "投诉": "言讼必有据也",
    "退货": "言往来有礼也",
    "排队": "言长幼有序也",
    "插队": "言敬让而不争也",
    "借钱": "言往来有礼也",
    "还钱": "言报施有礼也",
    "人情": "言礼尚往来也",
    "礼物": "言礼尚往来也",
    "请客": "言燕饮有节也",
    "面子": "言谦让自守也",
    "朋友": "言交友有义也",
    "聚会": "言燕饮有节也",
    "邻居": "言居邻有敬也",
    "装修": "言居邻有敬也",
    "噪音": "言居邻有敬也",
    "租房": "言取与有守也",
    "房东": "言取与有守也",
    "地铁": "言入乡有敬也",
    "公共场所": "言入乡有敬也",
    "让座": "言长幼有序也",
    "宠物": "言畜养有节也",
    "父母": "言孝养有敬也",
    "孝": "言孝养有敬也",
    "长辈": "言长幼有序也",
    "教育": "言教学相长也",
    "学习": "言学以成器也",
    "老师": "言教学相长也",
    "同学": "言忠信可以学礼也",
    "婚恋": "言婚配以礼也",
    "催婚": "言婚配以礼也",
    "相亲": "言婚配以礼也",
    "婚礼": "言婚配以礼也",
    "生病": "言医必慎也",
    "看病": "言医必慎也",
    "养老": "言孝养有敬也",
    "隐私": "言不窥人私也",
    "公益": "言天下为公也",
    "捐赠": "言不独亲其亲也",
    "纠纷": "言讼必有据也",
    "调解": "言敬让而不争也",
    "诉讼": "言讼必有据也",
    "法律": "言讼必有据也",
    "旅游": "言入乡有敬也",
    "理财": "言取与有守也",
    "消费": "言取与有守也",
    "省钱": "言分毋求多也",
    "离职": "言进退有时也",
    "升职": "言仕进有时也",
    "求职": "言仕进有时也",
    "礼义": "言礼以定分也",
}


FORCE = [
    ("加班", ["加班", "值班", "久役"]),
    ("借钱", ["借钱", "借我", "借了", "欠钱"]),
    ("还钱", ["还钱", "不还", "欠债"]),
    ("人情", ["点赞", "点了赞", "求赞"]),
    ("退货", ["退货", "退款", "瑕疵"]),
    ("快递", ["快递", "驿站", "送上门"]),
    ("外卖", ["外卖", "送餐"]),
    ("噪音", ["噪音", "吵", "装修"]),
    ("让座", ["让座"]),
    ("婚恋", ["催婚", "相亲", "结婚", "彩礼"]),
    ("隐私", ["隐私", "偷看", "翻手机"]),
    ("宠物", ["宠物", "遛狗", "猫"]),
]


def _choose(quotes: list[dict], text: str, used: str) -> dict:
    pool = [q for q in quotes if q["phrase"] not in used] or quotes
    # curated quotes carry score=100; prefer them over algorithmic hits
    if pool[0].get("score", 0) >= 50:
        return pool[0]
    top = pool[:3]
    seed = sum(ord(c) for c in text)
    return top[seed % len(top)]


def pick(text: str, used: str = "") -> dict | None:
    if not _INDEX:
        return None
    for topic, words in FORCE:
        if topic in _INDEX and any(w in text for w in words):
            q = _choose(_INDEX[topic]["quotes"], text, used)
            return {"book": q.get("book", "礼记"), "chapter": q.get("chapter", ""),
                    "text": q["phrase"], "full": q.get("full", q["phrase"]), "topics": [topic]}
    best, best_hits = None, 0
    for topic, data in _INDEX.items():
        hits = sum(1 for k in data.get("keywords", []) if k in text)
        if hits > best_hits:
            best, best_hits = topic, hits
    if best is None:
        best = "礼义" if "礼义" in _INDEX else next(iter(_INDEX), None)
    if best is None:
        return None
    q = _choose(_INDEX[best]["quotes"], text, used)
    return {"book": q.get("book", "礼记"), "chapter": q.get("chapter", ""),
            "text": q["phrase"], "full": q.get("full", q["phrase"]), "topics": [best]}


def pick_sishu(text: str, used: str = "") -> dict | None:
    if not SISHU:
        return None
    pool = [q for q in SISHU if q["phrase"] not in used] or SISHU
    best, best_hits = pool[0], -1
    for q in pool:
        hits = sum(1 for topic in q["topics"] if topic in text)
        if hits > best_hits:
            best, best_hits = q, hits
    return {"book": best["book"], "chapter": best["chapter"], "text": best["phrase"],
            "topics": best["topics"]}


def weave_long(text: str, q: dict, s: dict | None) -> str:
    topic = q["topics"][0] if q.get("topics") else "礼义"
    gloss = GLOSS.get(topic, "言礼有常也")
    clause = f"《{q.get('book', '礼记')}·{q['chapter']}》曰：“{q['text']}”，{gloss}。"
    if s:
        clause += f"《{s['book']}》曰：“{s['text']}”，可与上相发也。"
    parts = re.findall(r"[^。！？]*[。！？]|[^。！？]+$", text.strip())
    parts = [p for p in parts if p.strip()]
    if len(parts) >= 3:
        return "".join(parts[:-1]) + clause + parts[-1]
    if len(parts) == 2:
        return parts[0] + clause + parts[1]
    return text.rstrip() + clause


def weave(text: str, q: dict) -> str:
    topic = q["topics"][0] if q.get("topics") else "礼义"
    gloss = GLOSS.get(topic, "言礼有常也")
    clause = f"《{q.get('book', '礼记')}·{q['chapter']}》曰：“{q['text']}”，{gloss}。"
    parts = re.findall(r"[^。！？]*[。！？]|[^。！？]+$", text.strip())
    parts = [s for s in parts if s.strip()]
    if len(parts) >= 3:
        return "".join(parts[:-1]) + clause + parts[-1]
    if len(parts) == 2:
        return parts[0] + clause + parts[1]
    return text.rstrip() + clause
