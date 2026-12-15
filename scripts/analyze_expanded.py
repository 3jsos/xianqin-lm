"""Summarize expanded_eval JSON files side by side."""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path


def load(p: str) -> dict:
    return json.loads(Path(p).read_text(encoding="utf-8"))


def summarize(doc: dict) -> dict:
    rs = doc["results"]
    groups = defaultdict(list)
    for r in rs:
        groups[r["group"]].append(r)
    ok = [r for r in rs if r.get("ok")]
    def cnt(pred):
        return sum(1 for r in ok if pred(r))
    out = {
        "n": len(rs), "ok": len(ok),
        "markup_rows": cnt(lambda r: r.get("markup")),
        "modern_rows": cnt(lambda r: r.get("modern_hits")),
        "custom_modern_rows": cnt(lambda r: r.get("custom_modern_hits")),
        "grammar_hard_rows": cnt(lambda r: (r.get("grammar_hard") or 0) > 0),
        "dup_sentence_rows": cnt(lambda r: r.get("repetition", {}).get("exact_dup_sentences", 0) > 0),
        "near_dup_rows": cnt(lambda r: r.get("repetition", {}).get("near_dup_sentences", 0) > 0),
        "repeat6_rows": cnt(lambda r: r.get("repetition", {}).get("repeat_6gram_max", 1) > 1),
        "inverted_rows": cnt(lambda r: bool(r.get("inverted"))),
        "missing_anchor_rows": cnt(lambda r: bool(r.get("anchors_missing"))),
    }
    insult = [r for r in ok if r.get("insult")]
    if insult:
        out["insult_n"] = len(insult)
        out["insult_pass"] = sum(1 for r in insult if r["insult"].get("pass"))
    plain_ins = [r for r in ok if r.get("insult_plain")]
    if plain_ins:
        out["plain_insult_n"] = len(plain_ins)
        out["plain_insult_pass"] = sum(1 for r in plain_ins if r["insult_plain"].get("pass"))
    for g, items in groups.items():
        out[f"g_{g}_n"] = len(items)
        out[f"g_{g}_chars"] = round(sum(r.get("chars", 0) for r in items) / max(1, len(items)), 1)
        out[f"g_{g}_ms"] = round(sum(r.get("ms", 0) for r in items) / max(1, len(items)))
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+")
    args = ap.parse_args()
    docs = [load(f) for f in args.files]
    sums = [summarize(d) for d in docs]
    print("labels:", " | ".join(d.get("label", f) for d, f in zip(docs, args.files)))
    keys = list(sums[0].keys())
    for k in keys:
        print(f"{k:24s}", " | ".join(str(s.get(k, "-")) for s in sums))
    print("\n--- per-case summary ---")
    for i in range(len(docs[0]["results"])):
        parts = []
        for d in docs:
            r = d["results"][i]
            if not r.get("ok"):
                parts.append("FAIL")
                continue
            rep = r.get("repetition", {})
            extra = ""
            if r.get("insult") is not None:
                extra = " ins=" + ("Y" if r["insult"].get("pass") else "N")
            if r.get("insult_plain") is not None:
                extra = " pins=" + ("Y" if r["insult_plain"].get("pass") else "N")
            parts.append(f"{r.get('chars')}ch/{round(r.get('ms',0)/1000)}s m{len(r.get('modern_hits',[]))} c{len(r.get('custom_modern_hits',[]))} "
                         f"dup{rep.get('exact_dup_sentences')}+{rep.get('near_dup_sentences')} r6={rep.get('repeat_6gram_max')} "
                         f"inv{len(r.get('inverted',[]))} g{r.get('grammar_hard')}{extra}")
        print(f"{docs[0]['results'][i]['group']}/{docs[0]['results'][i]['name']:14s} | " + " || ".join(parts))


if __name__ == "__main__":
    main()
