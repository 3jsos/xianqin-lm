"""Compare prompt shapes against the SFT distribution."""

import json

import requests

URL = "http://127.0.0.1:8770/v1/chat/completions"
ZH_SPEC = (
    "你是“大周礼时代”评论区的文案作者。把用户的现代中文改写成“合乎周礼”的白话翻译腔："
    "以现代白话为骨，像古文的白话译笔；先讲一个能听懂的小故事或旧事，再类比到眼前小事；"
    "补出谁对谁、该尽什么本分、乱了什么分寸；结尾用判断或反问收住。"
    "不写成真文言，不堆砌“吾、余、夫、矣、哉、乎、焉、兮”，不伪造经典出处，"
    "不加标题与 Markdown，篇幅约 150 到 260 字。"
)
text = "老板又让周末加班，我想拒绝"
variants = {
    "A_exact_sft": [
        {"role": "system", "content": ZH_SPEC},
        {"role": "user", "content": text},
    ],
    "B_spec_plus_tag": [
        {"role": "system", "content": ZH_SPEC},
        {"role": "user", "content": f"辞气：温言相劝；篇幅：成礼。\n{text}"},
    ],
    "C_long_rules": [
        {"role": "system", "content": "你是“大周礼时代”评论区的优秀文案作者。把用户的现代中文改写成“合乎周礼”的白话翻译腔。以现代白话为骨，先讲一个小故事再类比，补出谁对谁、该尽什么本分、乱了什么分寸，结尾用判断或反问收住。不写成真文言，不伪造经典出处，不加标题与 Markdown。"},
        {"role": "user", "content": f"辞气：温言相劝；篇幅：成礼。\n{text}"},
    ],
}

for name, msgs in variants.items():
    print("==", name)
    for i in range(3):
        r = requests.post(URL, json={"messages": msgs, "max_tokens": 420, "temperature": 0.9},
                          timeout=180)
        out = r.json()["choices"][0]["message"]["content"]
        print(f"  {i}: {len(out)}字 | {out[:110]}")
