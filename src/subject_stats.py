"""主语出现频次统计（两周语料）。

文言没有形态标记，且主语常省略，所以用可复核的句法位置口径：

* 以标点（，。！？；：、）切小句；
* 小句以否定词、助动词、副词、连词、语气词、介词起首 → 判为**零主语**（承前/对话省略）；
* 小句以代词起首 → **代词主语**；
* 以「者」结尾 → **者字结构主语**；以「所」起首 → **所字结构**；
* 其余视为**名词性主语**（含人名、国名、普通名词、并列名词）。

输出：data/clean/subject_stats.json + reports/subject_stats.md
"""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLEAN = ROOT / "data" / "clean"
OUT = ROOT / "data" / "clean" / "subject_stats.json"
MD = ROOT / "reports" / "subject_stats.md"

# only forms that actually head a subject NP; 而/若/夫/乃/之 are usually
# conjunctions, adverbs or object pronouns, so they belong to the zero-subject set
PRONOUNS = ["吾", "我", "予", "余", "朕", "汝", "女", "爾", "尔",
            "其", "彼", "此", "是", "斯", "兹", "茲", "之"]
# clause-initial forms that mean the subject is omitted (predicate starts here)
NO_SUBJECT = ["不", "弗", "毋", "勿", "未", "莫", "无", "無", "非", "否",
              "可", "能", "欲", "敢", "將", "将", "當", "当", "願", "愿", "宜", "須", "须",
              "已", "既", "遂", "乃", "則", "则", "而", "以", "故", "若", "雖", "虽", "然",
              "於是", "于是", "是故", "是以", "然則", "然则", "且", "亦", "復", "复", "又",
              "皆", "盡", "尽", "咸", "各", "相", "自", "見", "见", "被", "為", "为",
              "曰", "云", "謂", "谓", "對", "对", "問", "问", "答",
              "也", "矣", "乎", "哉", "焉", "兮", "耳", "夫"]
# common clause-initial verbs: a clause starting with one of these usually has
# no overt subject (承前省略 or dialogue ellipsis)
VERB_START = ["曰", "云", "謂", "谓", "對", "对", "問", "问", "答", "使", "令", "命",
              "請", "请", "召", "告", "言", "語", "语", "諫", "谏", "聞", "闻", "知",
              "見", "见", "觀", "观", "行", "往", "來", "来", "至", "入", "出", "歸", "归",
              "從", "从", "與", "与", "為", "为", "作", "立", "殺", "杀", "伐", "攻", "圍", "围",
              "敗", "败", "戰", "战", "取", "奔", "會", "会", "盟", "卒", "死", "生",
              "封", "葬", "祭", "享", "獻", "献", "賜", "赐", "賞", "赏", "罰", "罚",
              "讀書", "學", "学", "教", "習", "习", "食", "飲", "饮", "衣", "乘", "御"]
SPLIT = re.compile(r"[，。！？；：、\n]")
CJK = re.compile(r"[\u4e00-\u9fff]")


def classify(clause: str) -> str:
    c = clause.strip("“”「」『』（）() ")
    if len(c) < 2:
        return "skip"
    for w in PRONOUNS:
        if c.startswith(w) and len(c) > len(w):
            return "pronoun"
    for w in NO_SUBJECT + VERB_START:
        if c.startswith(w):
            return "zero"
    if c.endswith("者") and len(c) > 2:
        return "zhe"
    if c.startswith("所") and len(c) > 2:
        return "suo"
    if CJK.match(c[0]):
        return "nominal"
    return "skip"


def main() -> None:
    rows = [json.loads(l) for l in (CLEAN / "passages.jsonl").read_text(encoding="utf-8").splitlines()]
    era_counts = defaultdict(Counter)
    book_counts = defaultdict(Counter)
    pron_by_era = defaultdict(Counter)
    wo_subj = Counter()
    wo_obj = Counter()

    for r in rows:
        era, book = r["era"], r["book"]
        for clause in SPLIT.split(r["text"]):
            kind = classify(clause)
            if kind == "skip":
                continue
            era_counts[era][kind] += 1
            book_counts[book][kind] += 1
            if kind == "pronoun":
                c0 = clause.strip("“”「」『』（）() ")
                pron_by_era[era][c0[0]] += 1
            c = clause.strip()
            if "我" in c:
                if c.startswith("我"):
                    wo_subj[era] += 1
                else:
                    wo_obj[era] += 1
            if "吾" in c:
                if c.startswith("吾"):
                    wo_subj[era] += 1
                else:
                    wo_obj[era] += 1

    def summarize(counter: Counter) -> dict:
        total = sum(counter.values())
        pron = counter["pronoun"]
        zero = counter["zero"]
        return {
            "clauses": total,
            "overt_subject": round((total - zero) / max(1, total), 3),
            "zero_subject": round(zero / max(1, total), 3),
            "pronoun_share": round(pron / max(1, total), 3),
            "types": {k: round(v / max(1, total), 3) for k, v in counter.items()},
        }

    stats = {era: summarize(c) for era, c in era_counts.items()}
    books = {b: summarize(c) for b, c in book_counts.items() if sum(c.values()) >= 500}

    medians = {}
    for era in ("西周", "春秋", "战国", "秦汉"):
        vals = [s["overt_subject"] for b, s in books.items()
                if b in [r["book"] for r in rows if r["era"] == era]]
        if vals:
            medians[era] = round(sorted(vals)[len(vals) // 2], 3)

    OUT.write_text(json.dumps({"by_era": stats, "by_book": books, "median_overt": medians,
                               "pronouns_by_era": {e: c.most_common(12) for e, c in pron_by_era.items()},
                               "wo_subject": dict(wo_subj), "wo_object": dict(wo_obj)},
                              ensure_ascii=False, indent=2), encoding="utf-8")

    order = [e for e in ("西周", "春秋", "战国", "秦汉") if e in stats]
    lines = ["# 主语出现频次（语料实测）", "",
             "口径：以标点切小句；以否定词/助动/副词/连词起首记为零主语；以代词起首记代词主语；"
             "「者」字结构、「所」字结构单列；其余为名词性主语。", "",
             "| 时代 | 小句数 | 显性主语率 | 零主语率 | 代词主语率 |",
             "| --- | --- | --- | --- | --- |"]
    for e in order:
        s = stats[e]
        lines.append(f"| {e} | {s['clauses']:,} | {s['overt_subject']:.1%} | {s['zero_subject']:.1%} | {s['pronoun_share']:.1%} |")
    if medians:
        lines += ["", "按书中位数（显性主语率）：" + "、".join(f"{k} {v:.1%}" for k, v in medians.items())]
    lines += ["", "## 分书（小句 ≥500）", "", "| 书 | 小句 | 显性主语 | 零主语 | 代词主语 |", "| --- | --- | --- | --- | --- |"]
    for b in sorted(books, key=lambda x: -books[x]["clauses"])[:25]:
        s = books[b]
        lines.append(f"| {b} | {s['clauses']:,} | {s['overt_subject']:.1%} | {s['zero_subject']:.1%} | {s['pronoun_share']:.1%} |")
    lines += ["", "## 我/吾 作主语与作宾语", "", "| 时代 | 我/吾 居句首 | 我/吾 非句首 |", "| --- | --- | --- |"]
    for e in order:
        lines.append(f"| {e} | {wo_subj.get(e,0)} | {wo_obj.get(e,0)} |")
    lines += ["", "## 代词主语分布（每代前 8）", ""]
    for e in order:
        top = pron_by_era[e].most_common(8)
        lines.append(f"- {e}：" + "、".join(f"{w}{n}" for w, n in top))
    MD.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print({e: s["clauses"] for e, s in stats.items()})
    print("overt", {e: s["overt_subject"] for e, s in stats.items()})
    print("median", medians)


if __name__ == "__main__":
    main()
