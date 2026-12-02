"""Render reports/eval.json into a Markdown comparison table."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
data = json.loads((ROOT / "reports/eval.json").read_text(encoding="utf-8"))
if isinstance(data, dict):
    data = [data]

order = {"base": 0, "cpt": 1, "sft": 2}
data.sort(key=lambda r: order.get(r["label"], 9))

rows = []
for r in data:
    w = r.get("agg_文言", {})
    z = r.get("agg_问礼", {})
    p = r.get("agg_释礼", {})
    rows.append({
        "模型": r["label"],
        "困惑度": r.get("ppl", "-"),
        "文言虚词/千字": w.get("classical_per_1k", "-"),
        "现代助词/千字": w.get("modern_per_1k", "-"),
        "平均句长": w.get("sent_len", "-"),
        "二元重复度": w.get("distinct2", "-"),
        "语料覆盖率": w.get("corpus_cov", "-"),
        "问礼字数": z.get("chars", "-"),
        "问礼现代助词": z.get("modern_per_1k", "-"),
    })

cols = list(rows[0].keys())
lines = ["| " + " | ".join(cols) + " |", "| " + " | ".join("---" for _ in cols) + " |"]
for row in rows:
    lines.append("| " + " | ".join(str(row[c]) for c in cols) + " |")
print("\n".join(lines))
(ROOT / "reports/comparison.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
