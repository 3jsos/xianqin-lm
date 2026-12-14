"""Strip Wikisource template / conversion markup from existing derived data.

    python src/clean_markup.py

Handles {{...}} (including nested), -{...}-, [[...]] and stray braces.
Useful when data was built before the cleaner in build_corpus.py was fixed.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLEAN = ROOT / "data" / "clean"
TEMPLATE = re.compile(r"\{\{[^{}]*\}\}")
CONVERT = re.compile(r"-\{([^{}]*)\}-")
LINK = re.compile(r"\[\[(?:[^|\]]*\|)?([^\]]*)\]\]")


def clean(s: str) -> str:
    for _ in range(8):
        s2 = TEMPLATE.sub("", s)
        if s2 == s:
            break
        s = s2
    s = CONVERT.sub(r"\1", s)
    s = LINK.sub(r"\1", s)
    s = s.replace("{{", "").replace("}}", "").replace("[[", "").replace("]]", "")
    s = s.replace("-{", "").replace("}-", "").replace("*|", "")
    return s


def main() -> None:
    total = changed = 0
    p = CLEAN / "passages.jsonl"
    rows = []
    with p.open(encoding="utf-8") as fh:
        for line in fh:
            r = json.loads(line)
            total += 1
            new = clean(r["text"])
            if new != r["text"]:
                changed += 1
                r["text"] = new
            if "chars" in r:
                r["chars"] = len(r["text"])
            rows.append(r)
    with p.open("w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"passages: {changed}/{total} rows cleaned")

    for name in ("sft.jsonl", "tone_sft.jsonl", "preserve_sft.jsonl", "insult_sft.jsonl"):
        p = CLEAN / name
        if not p.exists():
            continue
        rows = []
        changed = 0
        with p.open(encoding="utf-8") as fh:
            for line in fh:
                r = json.loads(line)
                before = json.dumps(r, ensure_ascii=False)
                for m in r.get("messages", []):
                    if isinstance(m.get("content"), str):
                        m["content"] = clean(m["content"])
                after = json.dumps(r, ensure_ascii=False)
                if before != after:
                    changed += 1
                rows.append(r)
        with p.open("w", encoding="utf-8") as fh:
            for r in rows:
                fh.write(json.dumps(r, ensure_ascii=False) + "\n")
        print(f"{name}: {changed} rows cleaned")


if __name__ == "__main__":
    main()
