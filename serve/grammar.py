"""Rule-based 两周 grammar linter for generated text.

Hard rules are forms that are absent or vanishingly rare in the 西周/春秋
reference corpus and unmistakably modern; soft rules are later-but-attested
forms worth flagging without rejecting.
"""

from __future__ import annotations

import re

HARD_WORDS = [
    "你", "您", "她", "它", "們", "们", "這", "这", "甚麼", "什么",
    "怎麼", "怎么", "哪裡", "哪里", "嗎", "吗", "呢", "吧", "啊", "的", "了",
    "著", "着", "過", "过", "被", "自己", "大家", "東西", "东西", "事情",
    "問題", "问题", "因為", "因为", "然后", "雖然", "虽然", "如果",
]
# 他/那/所以/得 are attested early in other senses, so only flag them softly
SOFT_WORDS = ["邪", "耶", "孰与", "孰與", "而已", "得", "他", "那", "所以"]

SOFT_PATTERNS = {
    "为…所（晚出被动）": re.compile(r"为[^。！？]{0,10}所"),
    "为…所（晚出被动）2": re.compile(r"為[^。！？]{0,10}所"),
}


def check(text: str) -> dict:
    hits = []
    for w in HARD_WORDS:
        start = 0
        while True:
            i = text.find(w, start)
            if i < 0:
                break
            hits.append({"level": "hard", "word": w, "context": text[max(0, i - 6):i + 8]})
            start = i + len(w)
    soft = []
    for w in SOFT_WORDS:
        i = text.find(w)
        if i >= 0:
            soft.append({"level": "soft", "word": w, "context": text[max(0, i - 6):i + 8]})
    for name, pat in SOFT_PATTERNS.items():
        m = pat.search(text)
        if m:
            soft.append({"level": "soft", "word": name, "context": m.group(0)})
    hard_n = len(hits)
    soft_n = len(soft)
    n = max(1, len([c for c in text if "\u4e00" <= c <= "\u9fff"]))
    return {
        "hard": hard_n,
        "soft": soft_n,
        "hits": (hits + soft)[:10],
        "per_100": round(hard_n / n * 100, 2),
        "ok": hard_n == 0,
    }
