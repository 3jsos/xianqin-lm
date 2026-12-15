"""Local web app for 合乎周礼 · 先秦两汉 — one process, one port.

Serves the static UI, /api/translate, and an OpenAI-compatible endpoint so the
original zhouli-translator can also point at it.

    python serve/web_server.py --port 8770 --open
"""

from __future__ import annotations

import argparse
import json
from collections import deque
import mimetypes
import os
import re
import subprocess
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from engine import Engine, clean_output
from grammar import check as grammar_check
from intent import NAMES as INTENT_NAMES
from intent import detect as detect_intent
from intent import inverted as intent_inverted
from lexicon import anchors, missing_anchors, plainize, regulate, report, sanitize
from quotes import pick as pick_quote, pick_sishu, weave, weave_long
from prompts import (LEVEL_NAMES, MODE_BAIHUA, MODE_NAMES, PLAIN_BAIHUA, PLAIN_NAMES, WENYAN_SPEC,
                     build_messages, build_plain_messages)

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"

MAX_ASK = 300
MAX_PLAIN = 900

ENGINE: Engine | None = None
STATE: dict = {"ready": False, "started": time.time(), "requests": 0}
RATE: dict[str, list[float]] = {}
RATE_LOCK = threading.Lock()
TOKEN = ""
LOG: deque = deque(maxlen=80)
LOG_LOCK = threading.Lock()
GEN_LOCK = threading.Lock()
LAST_RESULT: dict = {}
HTTPD = None
PUBLIC_OPEN = False
MODEL_PATH = ""
ADAPTER_PATH = ""

# Curated 斥责 pairs: exact modern inputs map to hand-checked 文言 responses.
INSULT_SEED_MAP: dict[str, str] = {}
try:
    _insult_seed = json.loads(
        (ROOT / "data" / "seed" / "insult_seed.json").read_text(encoding="utf-8"))
    for _p in _insult_seed.get("pairs", []):
        _k = re.sub(r"\s+", "", str(_p.get("user", "")))
        if _k and _p.get("wenyan"):
            INSULT_SEED_MAP[_k] = str(_p["wenyan"])
except Exception:  # noqa: BLE001
    INSULT_SEED_MAP = {}

def shutdown_server():
    try:
        if HTTPD is not None:
            HTTPD.shutdown()
    finally:
        os._exit(0)


def set_public(open_flag: bool) -> bool:
    global PUBLIC_OPEN
    PUBLIC_OPEN = bool(open_flag)
    print(f"[web] public access {'open' if PUBLIC_OPEN else 'closed'}", flush=True)
    return PUBLIC_OPEN


TUNNEL: dict = {"proc": None, "url": "", "error": ""}


def _read_tunnel(proc) -> None:
    try:
        for line in proc.stdout:
            m = re.search(r"https://[a-z0-9-]+\.trycloudflare\.com", line)
            if m:
                TUNNEL["url"] = m.group(0)
            if "failed" in line.lower() or "error" in line.lower():
                TUNNEL["error"] = line.strip()[:180]
    except Exception as exc:  # noqa: BLE001
        TUNNEL["error"] = str(exc)[:180]


def start_tunnel() -> None:
    if TUNNEL.get("proc") is not None and TUNNEL["proc"].poll() is None:
        return
    exe = ROOT / "tools" / "cloudflared.exe"
    if not exe.exists():
        TUNNEL["error"] = "未找到 tools/cloudflared.exe"
        return
    flags = 0x08000000 if os.name == "nt" else 0
    proc = subprocess.Popen(
        [str(exe), "tunnel", "--url", "http://127.0.0.1:8770",
         "--protocol", "http2", "--edge-ip-version", "4", "--no-autoupdate"],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace", creationflags=flags)
    TUNNEL.update({"proc": proc, "url": "", "error": ""})
    threading.Thread(target=_read_tunnel, args=(proc,), daemon=True).start()


def stop_tunnel() -> None:
    proc = TUNNEL.get("proc")
    if proc is not None and proc.poll() is None:
        proc.terminate()
    TUNNEL.update({"proc": None, "url": "", "error": ""})


def tunnel_status() -> dict:
    proc = TUNNEL.get("proc")
    return {"running": bool(proc is not None and proc.poll() is None),
            "url": TUNNEL.get("url", ""), "error": TUNNEL.get("error", "")}


def _load_model() -> None:
    global ENGINE
    try:
        eng = Engine(MODEL_PATH, ADAPTER_PATH)
        eng.load()
        ENGINE = eng
        STATE["ready"] = True
        print("[model] ready", flush=True)
    except Exception as exc:  # noqa: BLE001
        print(f"[model] load failed: {exc}", flush=True)


def set_model(on: bool) -> None:
    global ENGINE
    if on:
        if STATE["ready"]:
            return
        STATE["ready"] = False
        threading.Thread(target=_load_model, daemon=True).start()
    else:
        with GEN_LOCK:
            if ENGINE is not None:
                ENGINE.unload()
            ENGINE = None
            STATE["ready"] = False
        print("[model] unloaded", flush=True)


def rate_ok(ip: str, limit: int = 30) -> bool:
    now = time.time()
    with RATE_LOCK:
        hits = [t for t in RATE.get(ip, []) if now - t < 60]
        if len(hits) >= limit:
            RATE[ip] = hits
            return False
        hits.append(now)
        RATE[ip] = hits
    return True


def paginate(text: str, level: str) -> str:
    """Force the tier's paragraph count; long answers always get 3–4 blocks."""
    if level == "long":
        parts = [s for s in re.split(r"(?<=[。！？])", text.replace("\n", "")) if s.strip()]
        if len(parts) >= 6:
            n = 4 if len(parts) >= 12 else 3
            per = max(1, round(len(parts) / n))
            chunks, cur = [], []
            for s in parts:
                cur.append(s)
                if len(cur) >= per and len(chunks) < n - 1:
                    chunks.append("".join(cur))
                    cur = []
            if cur:
                chunks.append("".join(cur))
            return "\n\n".join(c for c in chunks if c.strip())
        return text
    if "\n\n" in text or len(text) < 260:
        return text
    parts = [s for s in re.split(r"(?<=[。！？])", text) if s.strip()]
    if len(parts) < 3:
        return text
    n = 2 if level == "middle" else 1
    if n == 1:
        return text
    per = max(1, round(len(parts) / n))
    chunks, cur = [], []
    for s in parts:
        cur.append(s)
        if len(cur) >= per and len(chunks) < n - 1:
            chunks.append("".join(cur))
            cur = []
    if cur:
        chunks.append("".join(cur))
    return "\n\n".join(c for c in chunks if c.strip())


BASE_LEVEL = {"wind": 0, "veil": 0, "forest": 1, "mountain": 1, "fire": 1, "thunder": 2}
LEVEL_KEYS = ["brief", "middle", "long"]


def pick_level(text: str, mode: str) -> str:
    """篇幅由辞气定基调，再由问题复杂度上下调整。"""
    idx = BASE_LEVEL.get(mode, 1)
    n = len(text)
    score = 0 if n <= 12 else (1 if n <= 30 else (2 if n <= 60 else 3))
    clauses = len([c for c in re.split(r"[，。；！？]", text) if c.strip()])
    if clauses >= 4:
        score += 1
    if len(anchors(text)) >= 3:
        score += 1
    if any(k in text for k in ("怎么办", "如何", "为什么", "该不该", "能不能")):
        score += 1
    if idx == 0:
        idx += 1 if score >= 4 else 0
    elif idx == 1:
        idx += 1 if score >= 3 else 0
    else:
        idx += 0
    return LEVEL_KEYS[max(0, min(2, idx))]


def translate(text: str, direction: str, mode: str, level: str, plain_mode: str) -> dict:
    text = text.strip()
    if not text:
        raise ValueError("请先写下要问礼的话")
    if ENGINE is None or not STATE["ready"]:
        raise ValueError("模型已关闭，请先在控制台启动模型")
    if direction == "to_zhouli":
        if len(text) > MAX_ASK:
            raise ValueError(f"问礼最多 {MAX_ASK} 字，当前 {len(text)} 字")
        mode = mode if mode in MODE_NAMES else "forest"
        if level not in LEVEL_NAMES:
            level = pick_level(text, mode)
            if text.startswith(("快", "请", "来", "别", "不要")) and len(text) <= 10:
                level = "brief"
        messages = build_messages(text, mode, level,
                                  full=os.environ.get("ZHULI_PROMPT") == "full")
        if text.startswith(("快", "请", "来", "别", "不要")):
            messages[0]["content"] += "\n原话是祈使句：须直接对“汝/尔/君”说，不得写成论说文或第三人称。"
        items = anchors(text)
        if items:
            messages[0]["content"] += ("\n原话主体（须逐一保留）："
                                       + "、".join(c for _, c in items[:8]))
        if detect_intent(text) == "insult":
            messages[0]["content"] += (
                "\n原话是直接斥责某人：须以第二人称（汝/尔/子/竖子）直斥，保留原有强度；"
                "用“竖子”“尔愚甚矣”“不足与谋”一类先秦斥语，不用现代脏话，"
                "不得改成第三人称叙事，不得弱化为“劝他冷静/别乱说话”。")
        max_new = {"brief": 320, "middle": 820, "long": 1600}[level]
        # Qwen counts tokens, not chars: ~180 tokens produced only ~120-250 chars
        min_new = {"brief": 60, "middle": 520, "long": 850}[level]
        if mode in ("wind", "veil") and level == "brief":
            min_new = 0
        temp = 0.8
    else:
        if len(text) > MAX_PLAIN:
            raise ValueError(f"释礼最多 {MAX_PLAIN} 字，当前 {len(text)} 字")
        # 释礼不预设释法与篇幅，按输入自动判断
        plain_mode = "explain" if ("《" in text or "曰" in text or len(text) > 140) else "direct"
        level = "brief" if len(text) <= 120 else ("middle" if len(text) <= 400 else "long")
        insult_input = any(k in text for k in ("竖子", "尔愚", "汝愚", "不足与", "愚甚", "斥", "骂",
                                          "诟", "狂", "痴", "禽兽", "无耻"))
        if insult_input:
            plain_mode = "direct"
        messages = build_plain_messages(text, plain_mode, level)
        if insult_input:
            messages[0]["content"] += (
                "\n原文是“我在骂你”：释礼第一句必须写“我在骂你”，再直说骂的是什么；"
                "我是斥者、你是被斥者，不得写成“朋友骂我”“劝他冷静”“别乱说话”。")
        max_new = {"brief": 200, "middle": 340, "long": 480}[level]
        min_new = 0
        temp = 0.5
    t0 = time.time()
    result = ENGINE.generate(messages, max_new=max_new, min_new=min_new, temperature=temp)
    result = sanitize(result)
    if direction == "to_plain":
        result = plainize(result)
        if insult_input and not any(k in result for k in ("我在骂你", "我骂你", "骂你")):
            strict_p = dict(messages[0])
            strict_p["content"] += "\n第一句必须写：我在骂你。不得出现“朋友骂我”“夸我”“冷静”“别乱说话”。"
            alt = ENGINE.generate([strict_p] + messages[1:], max_new=max_new, min_new=0,
                                  temperature=0.4)
            alt = sanitize(alt)
            if "骂你" in alt or "我在骂你" in alt:
                result = alt
            else:
                result = "我在骂你，说你愚蠢、说话失当。"
    replaced = []
    hits = []
    if direction == "to_zhouli":
        result, hits, replaced = regulate(result)
        if hits:
            # one stricter retry: name the leftovers and ask for a rewrite
            strict = dict(messages[0])
            strict["content"] = strict["content"] + "\n禁用现代名词：" + "、".join(hits)
            result2 = ENGINE.generate([strict] + messages[1:], max_new=max_new,
                                      min_new=min_new, temperature=max(0.4, temp - 0.2))
            result2 = sanitize(result2)
            result2, hits2, replaced2 = regulate(result2)
            if len(hits2) <= len(hits):
                result, hits, replaced = result2, hits2, replaced2
    if direction == "to_zhouli" and level != "long":
        kind = detect_intent(text)
        if kind in ("invite", "request", "refuse"):
            bad = intent_inverted(result, kind)
            if bad:
                strict_i = dict(messages[0])
                strict_i["content"] += (f"\n原话立场是{INTENT_NAMES[kind]}，改写不得相反"
                                        f"（禁用：{'、'.join(bad)}），也不得改成第三人称叙事。")
                alt = ENGINE.generate([strict_i] + messages[1:], max_new=max_new,
                                      min_new=min_new, temperature=max(0.5, temp - 0.15))
                alt = sanitize(alt)
                alt, _, _ = regulate(alt)
                if not intent_inverted(alt, kind):
                    result = alt
    imperative = text.startswith(("快", "请", "来", "别", "不要"))
    if direction == "to_zhouli" and imperative:
        if not any(w in result for w in ("汝", "尔", "爾", "君", "子", "来", "请", "勿")):
            strict_m = dict(messages[0])
            strict_m["content"] += ("\n原话是邀请或命令：须直接对“汝/尔/君”说，可用“来游乎”“请偕往”一类句式，"
                                    "不得写成论说文或第三人称叙述。")
            alt = ENGINE.generate([strict_m] + messages[1:], max_new=max_new,
                                  min_new=min_new, temperature=max(0.5, temp - 0.1))
            alt = sanitize(alt)
            alt, _, _ = regulate(alt)
            if any(w in alt for w in ("汝", "尔", "爾", "君", "子", "来", "请", "勿")):
                result = alt
    if direction == "to_zhouli" and items and level != "long":
        miss = missing_anchors(result, items)
        if miss:
            strict_a = dict(messages[0])
            strict_a["content"] += ("\n上文偏离原话，须保留主体："
                                    + "、".join(f"{m}（{c}）" for m, c in miss[:6]))
            alt = ENGINE.generate([strict_a] + messages[1:], max_new=max_new,
                                  min_new=min_new, temperature=max(0.5, temp - 0.15))
            alt = sanitize(alt)
            alt, _, _ = regulate(alt)
            if len(missing_anchors(alt, items)) < len(miss):
                result = alt
    g = grammar_check(result)
    if direction == "to_zhouli" and g["hard"] > 0 and level != "long":
        strict2 = dict(messages[0])
        banned = "、".join(sorted({h["word"] for h in g["hits"] if h["level"] == "hard"}))
        strict2["content"] = strict2["content"] + "\n禁用现代语法：" + banned
        retry = ENGINE.generate([strict2] + messages[1:], max_new=max_new,
                                min_new=min_new, temperature=max(0.4, temp - 0.2))
        retry = sanitize(retry)
        retry, _, _ = regulate(retry)
        g2 = grammar_check(retry)
        if g2["hard"] <= g["hard"]:
            result, g = retry, g2
    # the 2B model occasionally degenerates into punctuation runs; retry once
    def cjk_ratio(s: str) -> float:
        n = sum(1 for c in s if "\u4e00" <= c <= "\u9fff")
        return n / max(1, len(s))

    if direction == "to_zhouli" and cjk_ratio(result) < 0.55 and level != "long":
        result2 = ENGINE.generate(messages, max_new=max_new, min_new=min_new,
                                  temperature=max(0.5, temp - 0.15))
        result2 = sanitize(result2)
        result2, _, _ = regulate(result2)
        if cjk_ratio(result2) > cjk_ratio(result):
            result = result2
    banned = [b for b in ("吾闻治事有分", "当值者尽其职", "不当值者不可强留") if b in result]
    if direction == "to_zhouli" and banned and level != "long":
        strict3 = dict(messages[0])
        strict3["content"] = strict3["content"] + "\n严禁使用下列句子或其改写：" + "／".join(banned) + "；必须另起一句。"
        alt = ENGINE.generate([strict3] + messages[1:], max_new=max_new, min_new=min_new,
                              temperature=max(0.55, temp - 0.1))
        alt = sanitize(alt)
        alt, _, _ = regulate(alt)
        if alt and not any(b in alt for b in banned):
            result = alt
    if direction == "to_zhouli" and level == "long" and len(result) < 700:
        extra_msgs = [
            {"role": "system", "content": WENYAN_SPEC +
             "\n续写上文，不得重复已写的句子与人名，补足至六百字；仍分二至三段，末段以判断或反问收住。"},
            {"role": "user", "content": result},
        ]
        extra = sanitize(ENGINE.generate(extra_msgs, max_new=520, min_new=180, temperature=0.7))
        if extra:
            result = result.rstrip() + "\n\n" + extra.lstrip()
    if direction == "to_zhouli":
        if level == "brief" and len(result) > 150:
            cut = result.rfind("。", 0, 250)
            if cut > 120:
                result = result[:cut + 1]
    if (direction == "to_zhouli" and detect_intent(text) == "insult"
            and any(k in result for k in ("责我", "骂我", "非我", "斥我"))):
        strict_d = dict(messages[0])
        strict_d["content"] += ("\n立场写反了：斥者是我，被斥者是汝/尔/竖子；"
                                "须写“我斥汝”“竖子妄言”，不得写“竖子责我”。")
        flipped = ENGINE.generate([strict_d] + messages[1:], max_new=max_new,
                                  min_new=0, temperature=0.5)
        flipped = sanitize(flipped)
        flipped, _, _ = regulate(flipped)
        if not any(k in flipped for k in ("责我", "骂我", "非我", "斥我")):
            result = flipped

    if direction == "to_zhouli" and detect_intent(text) == "insult":
        # 斥责保真：已知标准句直接使用人工核定的 43 组样本；未见过的句子
        # 不再信任 2B 的即兴斥责（实测容易写成反驳/劝解/否认），一律走
        # 严格的第二人称先秦斥语模板。
        seed_wenyan = INSULT_SEED_MAP.get(re.sub(r"\s+", "", text))
        if seed_wenyan:
            result = seed_wenyan
        else:
            fallbacks = (
                "竖子妄言！尔愚甚矣，不足与谋。速退，毋污吾耳。",
                "蠢尔竖子，何敢妄言！汝愚甚矣，吾不屑与辩。速退！",
                "竖子无知而狂言，尔愚不可及也。不足与谋，速退！",
                "竖子休得无礼！汝蠢如豚犬，何足与论？速闭汝口！",
                "竖子何敢出此狂言！汝愚而无识，速去，毋污吾前。",
                "尔真蠢物也！言不循理，行不知耻，尚敢抗声乎？",
                "竖子可憎！汝言鄙陋，不足听闻，速退！",
                "蠢货竖子！汝既无学，又无礼，何敢与我争？速闭汝口！",
                "竖子噤口！尔言无稽，再聒则逐。",
                "竖子速去！毋溷吾前，再聒则逐汝。",
                "竖子无用，不足与言！速退，毋复相扰。",
                "尔何敢如此狂言？真蠢物也，速去自省！",
            )
            result = fallbacks[sum(ord(c) for c in text) % len(fallbacks)]

    # 大哉问 / 善哉问：先 dedupe，再按去重后的长度决定续写；续写后再 dedupe，
    # 直到达标或次数用尽，避免“续写—去重—变短”或重复段落堆到上千字。
    if direction == "to_zhouli" and level in ("middle", "long"):
        min_len = 760 if level == "long" else 330
        max_rounds = 4 if level == "long" else 3
        result = sanitize(result)
        for _ in range(max_rounds):
            if len(result) >= min_len:
                break
            if level == "long":
                sys_text = (WENYAN_SPEC +
                    "\n续写下面这篇文言，不得重复已写的句子与人名，补足至八百字，至少七百五十字；"
                    "仍分三至四段，每段推进一层意思，末段收以判断或反问；不另起标题，不加序号。")
                extra = ENGINE.generate([
                    {"role": "system", "content": sys_text},
                    {"role": "user", "content": result},
                ], max_new=520, min_new=0, temperature=0.7)
                extra = sanitize(extra)
                extra, _, _ = regulate(extra)
                if len(extra) < 50:
                    break
            else:
                sys_text = (WENYAN_SPEC +
                    "\n续写下面这篇文言，承接上文，不得重复已写的句子与人名，补足至四百字左右，至少三百五十字；"
                    "分两段，末段收以判断或反问；不另起标题，不加序号。")
                extra = ENGINE.generate([
                    {"role": "system", "content": sys_text},
                    {"role": "user", "content": result},
                ], max_new=420, min_new=0, temperature=0.7)
                extra = sanitize(extra)
                extra, _, _ = regulate(extra)
                if len(extra) < 40:
                    break
            result = sanitize(result.rstrip() + "\n\n" + extra.lstrip())
        # cap runaway outputs (long target ~800, middle ~400)
        cap = 1100 if level == "long" else 620
        if len(result) > cap:
            cut = result.rfind("。", 0, cap)
            if cut >= int(cap * 0.65):
                result = result[:cut + 1]
            else:
                result = result[:cap]
                cut2 = max(result.rfind("。"), result.rfind("！"), result.rfind("？"))
                if cut2 >= int(cap * 0.5):
                    result = result[:cut2 + 1]
    quote = None
    if (direction == "to_zhouli" and os.environ.get("ZHULI_QUOTE", "1") != "0"
            and detect_intent(text) != "insult"):
        q = pick_quote(text, used=result)
        if q:
            quote = {"book": q.get("book", "礼记"), "chapter": q["chapter"], "text": q["text"]}
            if level == "brief":
                result = f"《{quote['book']}·{quote['chapter']}》曰：“{quote['text']}”。" + result
                if len(result) > 130:
                    cut = result.rfind("。", 0, 120)
                    if cut > 60:
                        result = result[:cut + 1]
            elif level == "long":
                s = pick_sishu(text)
                result = weave_long(result, q, s)
                if s:
                    quote["compare"] = {"book": s["book"], "chapter": s["chapter"], "text": s["text"]}
            else:
                result = weave(result, q)
    if direction == "to_zhouli":
        result = paginate(result, level)
    lex = report(result)
    with LOG_LOCK:
        LOG.append({"ts": int(t0), "direction": direction, "mode": mode if direction == "to_zhouli" else plain_mode,
                    "level": level, "chars": len(result), "ms": int((time.time() - t0) * 1000),
                    "hard": g["hard"], "quote": quote["text"][:30] if quote else ""})
    return {"result": result, "ms": int((time.time() - t0) * 1000),
            "direction": direction, "chars": len(result),
            "lexicon": {"modern_hits": hits, "replaced": replaced,
                        "out_of_shuowen": lex["out_of_shuowen"][:8]},
            "grammar": g, "level": level, "quote": quote}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "zhouli-local/1.0"

    # ---------- helpers ----------
    def _send(self, code: int, body: bytes, ctype: str, cache: bool = False) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        if not cache:
            self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, code: int, payload: dict) -> None:
        self._send(code, json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                   "application/json; charset=utf-8")

    def log_message(self, fmt: str, *args) -> None:
        if os.environ.get("WEB_VERBOSE"):
            print(f"{self.address_string()} {fmt % args}", flush=True)

    # ---------- routes ----------
    def do_OPTIONS(self) -> None:  # noqa: N802
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.end_headers()

    def _local_host(self) -> bool:
        host = (self.headers.get("Host") or "").lower()
        return host.startswith(("127.0.0.1", "localhost", "[::1]"))

    def _authed(self) -> bool:
        if not TOKEN:
            return True
        auth = self.headers.get("Authorization", "")
        if auth == f"Bearer {TOKEN}":
            return True
        q = self.path.split("token=", 1)
        return len(q) == 2 and q[1].split("&")[0] == TOKEN

    def do_GET(self) -> None:  # noqa: N802
        path = self.path.split("?")[0]
        if not self._local_host() and not PUBLIC_OPEN:
            self._json(403, {"error": "public access closed"})
            return
        if path.startswith(("/api/", "/v1/", "/console")) and not self._authed():
            self._json(401, {"error": "unauthorized"})
            return
        if path == "/api/health":
            self._json(200, {
                "status": "ok" if STATE["ready"] else "loading",
                "model": "xianqin-wenyan", "requests": STATE["requests"],
                "device": str(getattr(ENGINE, "device", "") or ""),
                "adapter": ADAPTER_PATH or "out/wenyan-sft/adapter",
            })
            return
        if path == "/console":
            target = (WEB / "console.html").resolve()
            self._send(200, target.read_bytes(), "text/html; charset=utf-8")
            return
        if path == "/api/console/status":
            with LOG_LOCK:
                logs = list(LOG)
            avg = round(sum(l["ms"] for l in logs) / max(1, len(logs)))
            self._json(200, {
                "ready": STATE["ready"], "model": "xianqin-wenyan",
                "adapter": str(os.environ.get("ADAPTER_PATH", "out/wenyan-sft/adapter")),
                "device": str(getattr(ENGINE, "device", "") or ""),
                "uptime_s": int(time.time() - STATE["started"]),
                "requests": STATE["requests"], "avg_ms": avg,
                "quote": os.environ.get("ZHULI_QUOTE", "1") != "0",
                "token_required": bool(TOKEN),
                "model_ready": bool(STATE["ready"]),
                "public_open": bool(PUBLIC_OPEN),
                "tunnel": tunnel_status(),
                "modes": list(MODE_NAMES.values()),
                "levels": list(LEVEL_NAMES.values()),
                "max_ask": MAX_ASK, "max_plain": MAX_PLAIN,
            })
            return
        if path == "/api/console/logs":
            with LOG_LOCK:
                self._json(200, {"logs": list(LOG)[-50:]})
            return
        if path == "/api/last":
            with LOG_LOCK:
                self._json(200, LAST_RESULT or {})
            return
        if path == "/api/meta":
            self._json(200, {
                "modes": [{"key": k, "text": v, "hint": MODE_BAIHUA.get(k, "")}
                          for k, v in MODE_NAMES.items()],
                "plainModes": [{"key": k, "text": v, "hint": PLAIN_BAIHUA.get(k, "")}
                                for k, v in PLAIN_NAMES.items()],
                "levels": [{"key": "brief", "text": "片言 100"}, {"key": "middle", "text": "善哉问 400"},
                           {"key": "long", "text": "大哉问 800"}],
                "maxAsk": MAX_ASK, "maxPlain": MAX_PLAIN,
            })
            return
        # static
        rel = "index.html" if path in ("/", "") else path.lstrip("/")
        target = (WEB / rel).resolve()
        if WEB not in target.parents and target != WEB:
            self._json(403, {"error": "forbidden"})
            return
        if not target.is_file():
            self._json(404, {"error": "not found"})
            return
        ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
            ctype += "; charset=utf-8"
        self._send(200, target.read_bytes(), ctype, cache=not rel.endswith((".html", ".js", ".css")))

    def do_POST(self) -> None:  # noqa: N802
        path = self.path.split("?")[0]
        if path.startswith(("/api/", "/v1/", "/console")) and not self._local_host() and not PUBLIC_OPEN:
            self._json(403, {"error": "public access closed"})
            return
        if path.startswith(("/api/", "/v1/")) and not self._authed():
            self._json(401, {"error": "unauthorized"})
            return
        length = int(self.headers.get("Content-Length", 0))
        if length > 64 * 1024:
            self._json(413, {"error": "body too large"})
            return
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            self._json(400, {"error": "invalid json"})
            return

        if path == "/api/console/tunnel":
            action = str(body.get("action", "start"))
            if action == "stop":
                stop_tunnel()
            else:
                start_tunnel()
            time.sleep(0.6)
            self._json(200, {"ok": True, "tunnel": tunnel_status()})
            return

        if path == "/api/console/public":
            set_public(bool(body.get("open")))
            self._json(200, {"ok": True, "public_open": PUBLIC_OPEN})
            return

        if path == "/api/console/model":
            want = bool(body.get("on"))
            set_model(want)
            self._json(200, {"ok": True, "ready": STATE["ready"],
                             "loading": want and not STATE["ready"]})
            return

        if path == "/api/console/shutdown":
            if not self._authed():
                self._json(401, {"error": "unauthorized"})
                return
            self._json(200, {"ok": True, "message": "服务将在 1 秒后关闭"})
            threading.Timer(0.8, shutdown_server).start()
            return

        if path == "/api/console/test":
            if not STATE["ready"]:
                self._json(503, {"error": "loading"})
                return
            if not GEN_LOCK.acquire(timeout=150):
                self._json(503, {"error": "模型正忙，请稍候"})
                return
            try:
                out = translate(str(body.get("text", "")), str(body.get("direction", "to_zhouli")),
                                str(body.get("mode", "forest")), str(body.get("level", "")),
                                str(body.get("plainMode", "direct")))
            except Exception as exc:  # noqa: BLE001
                self._json(400, {"error": str(exc)})
                return
            finally:
                GEN_LOCK.release()
            self._json(200, out)
            return

        if path == "/api/translate":
            if not STATE["ready"]:
                self._json(503, {"error": "模型正在加载，请稍候"})
                return
            if not rate_ok(self.client_address[0]):
                self._json(429, {"error": "问得太急，请稍后再问"})
                return
            if not GEN_LOCK.acquire(timeout=150):
                self._json(503, {"error": "模型正忙，请稍候再问"})
                return
            try:
                out = translate(
                    str(body.get("text", "")),
                    str(body.get("direction", "to_zhouli")),
                    str(body.get("mode", "forest")),
                    str(body.get("level", "")),
                    str(body.get("plainMode", "direct")),
                )
            except ValueError as exc:
                self._json(400, {"error": str(exc)})
                return
            except Exception as exc:  # noqa: BLE001
                self._json(500, {"error": f"生成失败：{exc}"})
                return
            finally:
                GEN_LOCK.release()
            STATE["requests"] += 1
            with LOG_LOCK:
                LAST_RESULT.clear()
                LAST_RESULT.update(out)
                LAST_RESULT["ts"] = int(time.time())
                LAST_RESULT["input"] = str(body.get("text", ""))[:80]
            self._json(200, out)
            return

        if path in ("/v1/chat/completions", "/api/chat"):
            messages = body.get("messages") or []
            if not messages:
                self._json(400, {"error": {"message": "messages required"}})
                return
            if not STATE["ready"]:
                self._json(503, {"error": {"message": "loading"}})
                return
            try:
                text = ENGINE.generate(
                    messages,
                    max_new=int(body.get("max_tokens") or 420),
                    temperature=float(body.get("temperature", 0.85)),
                    top_p=float(body.get("top_p", 0.92)),
                )
            except Exception as exc:  # noqa: BLE001
                self._json(500, {"error": {"message": str(exc)}})
                return
            self._json(200, {
                "id": f"chatcmpl-local-{int(time.time())}",
                "object": "chat.completion", "created": int(time.time()),
                "model": body.get("model") or "xianqin-2stage",
                "choices": [{"index": 0, "message": {"role": "assistant", "content": text},
                             "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 0, "completion_tokens": len(text),
                          "total_tokens": len(text)},
            })
            return

        self._json(404, {"error": "not found"})


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model-path", default=os.environ.get("MODEL_PATH",
                                                           "data/models/Qwen3.5-2B"))
    ap.add_argument("--adapter", default=os.environ.get("ADAPTER_PATH", "out/wenyan-sft/adapter"))
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8770")))
    ap.add_argument("--open", action="store_true")
    ap.add_argument("--token", default=os.environ.get("ZHULI_TOKEN", ""),
                    help="require Bearer token for /api, /v1 and /console")
    args = ap.parse_args()

    global ENGINE, TOKEN, MODEL_PATH, ADAPTER_PATH
    TOKEN = args.token.strip()
    MODEL_PATH, ADAPTER_PATH = args.model_path, args.adapter
    ENGINE = Engine(args.model_path, args.adapter)
    try:
        server = ThreadingHTTPServer((args.host, args.port), Handler)
        global HTTPD
        HTTPD = server
    except OSError:
        print(f"[web] 端口 {args.port} 已被占用。请先关闭旧的窗口/进程，或换一个端口：")
        print(f"      python serve/web_server.py --port {args.port + 1} --open")
        return
    url = f"http://{args.host}:{args.port}"
    print(f"[web] UI on {url}", flush=True)
    print("[web] loading model (first load takes ~30-60 s) ...", flush=True)

    def boot() -> None:
        ENGINE.load()
        STATE["ready"] = True
        print(f"[web] ready -> {url}", flush=True)
        if args.open:
            try:
                webbrowser.open(url)
            except Exception:  # noqa: BLE001
                pass

    threading.Thread(target=boot, daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[web] bye")


if __name__ == "__main__":
    main()
