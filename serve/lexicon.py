"""Char sanitation + 说文解字-based noun regulation for generated text.

Two jobs:
  sanitize()  drop tofu/PUA/radical characters that come from transcription
              placeholders in the corpus (□, �, U+E000–U+F8FF …)
  regulate()  replace modern nouns with classical ones and report leftovers;
              the 说文 headword set is used as a soft vocabulary reference.
"""

from __future__ import annotations

import difflib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LEX = ROOT / "data" / "lexicon"

JUNK = re.compile(r"[\u25A1\u25A0\uFFFD\uE000-\uF8FF\u2E80-\u2EFF\u2F00-\u2FDF\u31C0-\u31EF]")
EMOJI = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF\uFE0F\u200D\u2190-\u21FF\u27F0-\u27FF\u2B00-\u2BFF]")
CJK = re.compile(r"[\u3400-\u4DBF\u4E00-\u9FFF\uF900-\uFAFF]")

SHUOWEN: set[str] = set()
if (LEX / "shuowen_chars.txt").exists():
    SHUOWEN = set((LEX / "shuowen_chars.txt").read_text(encoding="utf-8"))

MAP: dict[str, str] = {}
FORBID: list[str] = []
if (LEX / "modern_map.json").exists():
    data = json.loads((LEX / "modern_map.json").read_text(encoding="utf-8"))
    MAP = data.get("modern_to_classical", {})
    FORBID = data.get("forbid", list(MAP))

_KEYS = sorted(MAP, key=len, reverse=True)
_FORBID_SORTED = sorted(set(FORBID), key=len, reverse=True)


STRAY_TAG = re.compile(r"</?[^>]{0,8}>")
META_TAG = re.compile(r"[\[【][^\]】]{0,24}[\]】]")


def _dedupe(text: str) -> str:
    """The 2B model sometimes repeats its whole answer after a broken token."""
    n = len(text)
    for size in range(n // 2, 24, -1):
        if text[:size] == text[size:2 * size]:
            return text[size:]
    return text


def _dedupe_sentences(text: str) -> str:
    """Drop sentences that repeat an earlier sentence (near-verbatim loops)."""
    sents = re.split(r"(?<=[。！？])", text)
    kept: list[str] = []
    for s in sents:
        s = s.strip()
        if not s:
            continue
        norm = re.sub(r"[，。！？；：、\s]", "", s)
        dup = False
        for prev in kept:
            p = re.sub(r"[，。！？；：、\s]", "", prev)
            if len(norm) < 4:
                continue
            if norm in p or p in norm or difflib.SequenceMatcher(None, norm, p).ratio() > 0.72:
                dup = True
                break
        if not dup:
            kept.append(s)
    return "".join(kept)


def sanitize(text: str) -> str:
    """Remove characters that render as tofu; drop sentences left with big holes."""
    text = STRAY_TAG.sub("", text)
    text = META_TAG.sub("", text)
    # wiki template / conversion markup leaked from the corpus (strip first,
    # before the sentence-level regexes can cut across template boundaries)
    for _ in range(6):
        cleaned = re.sub(r"\{\{[^{}]*\}\}", "", text)
        if cleaned == text:
            break
        text = cleaned
    text = re.sub(r"-\{([^{}]*)\}-", r"\1", text)
    text = text.replace("{{", "").replace("}}", "")
    # the model sometimes echoes the prompt tail
    text = re.sub(r"篇幅：[^。]*。?", "", text)
    text = re.sub(r"(至少写到|不得罗列与本题无关)[^。]*。?", "", text)
    text = re.sub(r"(原话|上文)主体（[^）]*）：[^。]*。?", "", text)
    text = re.sub(r"(此篇为|此档为|此档)[^。]*。?", "", text)
    text = re.sub(r"[^。]*(未列序号|未用白话虚词|四百字左右|两段成文)[^。]*。?", "", text)
    # meta commentary the 2B model sometimes appends after finishing the piece
    text = re.sub(r"[^。！？\n]*(论断清晰|无多余之辞|一层推进：)[^。！？\n]*[。！？]?", "", text)
    # leaked editing notes seen in the retrained candidate (e.g. "全文未改其义")
    text = re.sub(r"[^。！？\n]*(全文未改其义|仅使其可被看见|注分两段|增其可见|此处不谈|此处不逐|此题不应|不逐篇|逐篇评述|此非本意)[^。！？\n]*[。！？]?", "", text)
    # stray ASCII / control-like artifacts (e.g. "=0⸅|")
    text = re.sub(r"[=0-9A-Za-z|~^_`\\#@]+", "", text)
    text = text.replace("⸅", "").replace("\u2e05", "").replace("\u2e06", "")
    text = EMOJI.sub("", text)
    text = _dedupe(text.strip())
    text = _dedupe_sentences(text)
    if not JUNK.search(text):
        return text
    out = []
    for sent in re.split(r"(?<=[。！？])", text):
        if len(JUNK.findall(sent)) >= 2 and len(sent) < 12:
            continue
        cleaned = JUNK.sub("", sent)
        if cleaned.strip():
            out.append(cleaned)
    return "".join(out).strip()


def regulate(text: str) -> tuple[str, list[str], list[str]]:
    """Replace modern nouns; return (text, leftover_forbidden, replaced)."""
    replaced = [w for w in _KEYS if w in text]
    for word in replaced:
        text = text.replace(word, MAP[word])
    hits = [w for w in _FORBID_SORTED if w in text]
    return text, hits, replaced


ANCHOR_STOP = {"的", "了", "吗", "呢", "吧", "啊", "你", "您", "他", "她", "它",
               "我们", "你们", "咱们", "那", "这", "所以", "如果", "然后", "虽然", "因为"}


def anchors(text: str) -> list[tuple[str, str]]:
    """Modern subject concepts in the input and their classical equivalents."""
    return [(m, MAP[m]) for m in _KEYS if m in text and m not in ANCHOR_STOP and len(m) >= 2]


def missing_anchors(result: str, items: list[tuple[str, str]]) -> list[tuple[str, str]]:
    return [(m, c) for m, c in items if m not in result and c not in result]


PLAIN_BACK = {"休沐": "休假", "久役": "加班", "同列": "同事", "掌中物": "手机",
              "息偃": "休息", "假贷": "借钱", "偿": "还钱"}


def plainize(text: str) -> str:
    for k, v in PLAIN_BACK.items():
        text = text.replace(k, v)
    return text


def out_of_shuowen(text: str) -> list[str]:
    """Characters not attested as 说文 headwords (soft vocabulary report)."""
    return sorted({c for c in text if CJK.match(c) and c not in SHUOWEN})


def report(text: str) -> dict:
    chars = [c for c in text if CJK.match(c)]
    outside = out_of_shuowen(text)
    return {
        "chars": len(chars),
        "out_of_shuowen": outside[:20],
        "out_of_shuowen_ratio": round(len(outside) / max(1, len(set(chars))), 3),
        "modern_hits": [w for w in _FORBID_SORTED if w in text][:10],
    }
