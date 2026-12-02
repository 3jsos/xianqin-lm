"""Curated short quotes from the Four Books and Five Classics.

Used only by the long tier ("大哉问") as a comparison with the 三礼 quote.
Every line below was checked against data/clean/passages.jsonl.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "lexicon" / "sishu_quotes.json"

# (book, chapter, quoted phrase, topics)
CURATED = [
    ("论语", "學而第一", "学而时习之", ["学习", "教育"]),
    ("论语", "述而第七", "三人行，必有我师", ["学习", "交友", "同事"]),
    ("论语", "衞靈公第十五", "己所不欲，勿施于人", ["人情", "边界", "合作"]),
    ("论语", "子路第十三", "君子和而不同", ["合作", "调解", "纠纷"]),
    ("论语", "衞靈公第十五", "人无远虑，必有近忧", ["理财", "保险", "计划"]),
    ("论语", "衞靈公第十五", "工欲善其事，必先利其器", ["工作", "准备"]),
    ("论语", "季氏第十六", "不患寡而患不均", ["工资", "公平", "分配"]),
    ("论语", "里仁第四", "德不孤，必有邻", ["邻居", "公益", "朋友"]),
    ("孟子", "公孫丑下", "得道者多助", ["公益", "合作", "法律"]),
    ("孟子", "公孫丑下", "天时不如地利", ["旅游", "出行", "计划"]),
    ("孟子", "梁惠王上", "老吾老，以及人之老", ["父母", "孝", "养老", "让座"]),
    ("孟子", "滕文公下", "富贵不能淫", ["边界", "拒绝", "消费"]),
    ("孟子", "告子下", "生于忧患", ["加班", "压力", "创业"]),
    ("孟子", "盡心下", "民为贵", ["公益", "法律", "服务"]),
    ("周易", "乾", "天行健", ["学习", "运动", "创业"]),
    ("诗经", "關雎", "关关雎鸠", ["婚恋", "相亲", "婚礼"]),
    ("诗经", "木瓜", "投我以木桃", ["礼物", "人情", "还钱"]),
    ("论语", "泰伯第八", "战战兢兢", ["隐私", "谨慎", "风险"]),
    ("尚书", "五子之歌", "民惟邦本", ["公益", "法律", "物业"]),
    ("尚书", "大禹謨", "满招损，谦受益", ["面子", "谦让", "升职"]),
    ("尚书", "周官", "功崇惟志", ["求职", "升职", "创业"]),
    ("春秋左传", "隱公", "多行不义", ["纠纷", "投诉", "谣言"]),
    ("春秋左传", "襄公", "居安思危", ["保险", "理财", "安全"]),
    ("春秋左传", "宣公", "人谁无过", ["道歉", "调解", "改过"]),
    ("大学", "大學", "大学之道", ["教育", "修身", "学习"]),
    ("中庸", "中庸", "博学之，审问之", ["学习", "论文", "考试"]),
    ("中庸", "中庸", "凡事豫则立", ["会议", "计划", "合同"]),
    ("中庸", "中庸", "中也者，天下之大本", ["调解", "情绪", "面子"]),
]

LABEL = {"春秋左传": "左传"}


def main() -> None:
    rows = [json.loads(l) for l in (ROOT / "data/clean/passages.jsonl").read_text(encoding="utf-8").splitlines()]
    out = []
    for book, chapter, phrase, topics in CURATED:
        probe = phrase.split("，")[0][:4]
        full = None
        for r in rows:
            if book in ("大学", "中庸"):
                var = "大學" if book == "大学" else book
                ok = (r["book"] == "礼记" and (var in r["chapter"] or book in r["chapter"])
                      and probe in r["text"])
            else:
                ok = (r["book"] == book or LABEL.get(r["book"]) == book) and probe in r["text"]
            if ok:
                full = r["text"]
                break
        if full is None:
            print("MISS", book, phrase)
            continue
        out.append({"book": book, "chapter": chapter, "phrase": phrase, "topics": topics})
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(out)} quotes -> {OUT}")


if __name__ == "__main__":
    main()
