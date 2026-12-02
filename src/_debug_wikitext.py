import json
import re

import requests

API = "https://zh.wikisource.org/w/api.php"
UA = {"User-Agent": "xianqin-lm-research/1.0 (academic corpus build)"}

TEMPLATE = re.compile(r"\{\{[^{}]*\}\}")
TABLE = re.compile(r"\{\|.*?\|\}", re.S)
REF = re.compile(r"<ref[^>]*/>|<ref[^>]*>.*?</ref>", re.S)
COMMENT = re.compile(r"<!--.*?-->", re.S)
TAG = re.compile(r"<[^>]+>")
LINK = re.compile(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]")


def strip_wikitext(s: str) -> str:
    s = COMMENT.sub("", s)
    s = REF.sub("", s)
    s = TABLE.sub("", s)
    for _ in range(6):
        s2 = TEMPLATE.sub("", s)
        if s2 == s:
            break
        s = s2
    s = LINK.sub(r"\1", s)
    s = re.sub(r"^=+.*?=+\s*$", "", s, flags=re.M)
    s = TAG.sub("", s)
    s = s.replace("'''", "").replace("''", "")
    s = re.sub(r"^\s*[|!].*$", "", s, flags=re.M)
    s = re.sub(r"\n{2,}", "\n", s)
    return s.strip()


titles = ["論語/學而第一", "論語/為政第二", "論語/八佾第三"]
p = {"action": "query", "prop": "revisions", "rvslots": "main", "rvprop": "content",
     "titles": "|".join(titles), "format": "json", "formatversion": "2"}
r = requests.get(API, params=p, headers=UA, timeout=40)
d = r.json()
for pg in d["query"]["pages"]:
    raw = pg["revisions"][0]["slots"]["main"]["content"]
    txt = strip_wikitext(raw)
    print("==", pg["title"], "raw", len(raw), "clean", len(txt))
    print(txt[:300].replace("\n", " / "))
