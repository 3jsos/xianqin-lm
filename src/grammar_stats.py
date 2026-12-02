"""Corpus statistics behind the 两周 grammar/vocabulary spec.

Computes per-10k-character rates of function words, pronouns, negators and
sentence patterns for each era, then contrasts 西周/春秋 against 战国/秦汉 to
separate "core" forms from later drift.

Output: data/clean/grammar_stats.json + reports/grammar_stats.md
"""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLEAN = ROOT / "data" / "clean"
OUT = ROOT / "data" / "clean" / "grammar_stats.json"
MD = ROOT / "reports" / "grammar_stats.md"

EARLY = ("西周", "春秋")
LATE = ("战国", "秦", "秦汉", "汉初")

FUNCTION = ["之", "其", "而", "以", "于", "於", "与", "與", "为", "爲", "则", "則", "故",
            "是", "斯", "兹", "茲", "夫", "盖", "蓋", "然", "且", "乃", "遂", "亦", "复",
            "惟", "唯", "维", "維", "曰", "云", "谓", "謂", "所以", "是以", "然则", "然則",
            "于是", "於是", "然后", "然後", "若夫", "虽然", "雖然", "至于", "至於"]
PARTICLES = ["也", "矣", "乎", "哉", "焉", "兮", "耳", "尔", "爾", "已", "夫", "邪", "耶", "与", "與"]
PRONOUNS = ["吾", "我", "予", "余", "朕", "汝", "女", "尔", "爾", "若", "而", "乃", "其", "之",
            "彼", "此", "是", "斯", "兹", "茲", "他", "她", "它", "你", "您"]
NEGATORS = ["不", "弗", "毋", "勿", "未", "莫", "无", "無", "亡", "非", "否", "未曾", "未尝"]
LATE_MARKERS = ["被", "們", "们", "這", "这", "那", "甚麼", "什么", "怎麼", "怎么", "哪裡", "哪里",
                "著", "着", "過", "过", "得", "地", "的", "了", "嗎", "吗", "呢", "吧", "啊",
                "自己", "大家", "東西", "东西", "事情", "問題", "问题", "因為", "因为", "所以"]

PATTERNS = {
    "判断句 …者…也": r"者[^。！？]{0,20}也[。！？]",
    "判断句 …也": r"[^。！？]{2,12}也[。！？]",
    "被动 见…于": r"见[^。！？]{0,12}于",
    "被动 为…所": r"为[^。！？]{0,10}所",
    "疑问 何…之有": r"何[^。！？]{0,10}之有",
    "宾语前置 唯…是": r"唯[^。！？]{0,8}是",
    "反问 不亦…乎": r"不亦[^。！？]{0,8}乎",
    "比较 孰与": r"孰与",
    "假设 若…则": r"若[^。！？]{0,16}则",
    "因果 是以": r"是以",
    "转折 然则": r"然则",
}


def rate(text: str, word: str) -> float:
    return text.count(word) / max(1, len(text)) * 10000


def main() -> None:
    by_era: dict[str, list[str]] = defaultdict(list)
    by_book: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    for line in (CLEAN / "passages.jsonl").read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        by_era[r["era"]].append(r["text"])
        by_book[r["era"]][r["book"]].append(r["text"])

    stats: dict[str, dict] = {}
    for era, texts in by_era.items():
        text = "".join(texts)
        n = len(text)
        stats[era] = {
            "chars": n,
            "function": {w: round(rate(text, w), 2) for w in FUNCTION},
            "particles": {w: round(rate(text, w), 2) for w in PARTICLES},
            "pronouns": {w: round(rate(text, w), 2) for w in PRONOUNS},
            "negators": {w: round(rate(text, w), 2) for w in NEGATORS},
            "late_markers": {w: round(rate(text, w), 2) for w in LATE_MARKERS},
            "patterns": {k: len(re.findall(v, text)) for k, v in PATTERNS.items()},
            "avg_sentence": round(n / max(1, len(re.findall(r"[。！？]", text))), 2),
        }

    # per-book medians control for one huge book (e.g. 史記) dominating an era
    medians: dict[str, dict[str, float]] = {}
    for era, books in by_book.items():
        per_book = []
        for texts in books.values():
            text = "".join(texts)
            if len(text) < 2000:
                continue
            per_book.append({w: rate(text, w) for w in FUNCTION + PARTICLES + PRONOUNS + NEGATORS})
        if per_book:
            keys = per_book[0].keys()
            medians[era] = {w: round(sorted(b[w] for b in per_book)[len(per_book) // 2], 2) for w in keys}
    stats["medians"] = medians

    early_text = "".join(t for e in EARLY for t in by_era.get(e, []))
    late_text = "".join(t for e in LATE for t in by_era.get(e, []))
    contrast = {}
    for w in FUNCTION + PARTICLES + PRONOUNS + NEGATORS:
        e, l = rate(early_text, w), rate(late_text, w)
        contrast[w] = {"early": round(e, 2), "late": round(l, 2),
                       "ratio": round((l + 0.05) / (e + 0.05), 2)}

    # forms absent from the early corpus but common later
    early_absent = []
    for w in FUNCTION + PARTICLES + PRONOUNS + NEGATORS + LATE_MARKERS:
        e, l = rate(early_text, w), rate(late_text, w)
        if e == 0 and l >= 0.5:
            early_absent.append((w, round(l, 2)))
    stats["early_absent"] = early_absent

    OUT.write_text(json.dumps({"by_era": stats, "contrast": contrast},
                              ensure_ascii=False, indent=2), encoding="utf-8")

    order = [e for e in ("西周", "春秋", "战国", "秦汉") if e in stats]
    med = stats.get("medians", {})
    lines = ["# 两周语法统计（语料实测，每万字，按书取中位数）", "",
             "| 词 | " + " | ".join(order) + " |", "| --- | " + " | ".join("---" for _ in order) + " |"]
    for label, words in (("虚词", FUNCTION), ("语气词", PARTICLES), ("代词", PRONOUNS), ("否定词", NEGATORS)):
        lines.append(f"| **{label}** | " + " | ".join("" for _ in order) + " |")
        for w in words:
            vals = []
            for e in order:
                v = med.get(e, {}).get(w)
                if v is None:
                    v = stats[e]["function"].get(w, stats[e]["particles"].get(w, stats[e]["pronouns"].get(w, stats[e]["negators"].get(w, 0))))
                vals.append(str(v))
            lines.append(f"| {w} | " + " | ".join(vals) + " |")
    lines += ["", "## 句法格式（次数 / 每十万字）", "",
              "| 格式 | " + " | ".join(order) + " |", "| --- | " + " | ".join("---" for _ in order) + " |"]
    for name in PATTERNS:
        vals = []
        for e in order:
            n = stats[e]["patterns"].get(name, 0)
            vals.append(f"{n / max(1, stats[e]['chars']) * 100000:.1f}")
        lines.append(f"| {name} | " + " | ".join(vals) + " |")
    lines.append("")
    lines.append("晚出形式（西周春秋为 0、战国后常见）：" + "、".join(f"{w}({r})" for w, r in stats.get("early_absent", [])))
    lines.append("")
    MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({e: s["chars"] for e, s in stats.items() if "chars" in s}, ensure_ascii=False))
    print("early chars", len(early_text), "late chars", len(late_text))
    top = sorted(contrast.items(), key=lambda kv: -kv[1]["ratio"])[:12]
    print("late-leaning:", [(k, v["early"], v["late"], v["ratio"]) for k, v in top])
    top2 = sorted(contrast.items(), key=lambda kv: kv[1]["ratio"])[:12]
    print("early-leaning:", [(k, v["early"], v["late"], v["ratio"]) for k, v in top2])


if __name__ == "__main__":
    main()
