"""Intent guard: keep the speaker's stance from being inverted.

The 2B model occasionally rewrites an invitation as a refusal (or vice versa),
especially on very short inputs. This module detects the input stance and the
opposite markers in the output so the server can retry once.
"""

from __future__ import annotations

INVITE = ("快来", "来吧", "一起来", "来玩", "来游泳", "请你来", "欢迎", "加入我们", "一起去")
REQUEST = ("帮我", "请帮", "能不能", "可以吗", "麻烦", "求你", "想请")
REFUSE = ("不要", "别", "拒绝", "不想", "不去", "不干", "算了")
INSULT = ("傻逼", "傻b", "傻X", "傻x", "蠢货", "蠢", "脑残", "白痴", "废物", "垃圾", "滚", "去死",
          "妈的", "他妈", "操你", "fuck", "shit", "idiot", "没救", "混蛋", "畜生",
          "王八蛋", "狗东西", "蠢猪", "贱人", "垃圾玩意", "废物东西")
ASK = ("怎么办", "如何", "为什么", "该不该", "要不要", "怎么")

OPPOSITE = {
    "invite": ("阻止", "不许", "禁止", "拒绝", "不要来", "不让他", "劝他别"),
    "request": ("拒绝", "不许", "不准", "不能帮"),
    "refuse": ("必须", "应当去", "一定要"),
}

NAMES = {"invite": "邀请", "request": "请求", "refuse": "拒绝", "ask": "询问",
         "insult": "斥责", "statement": "陈述"}


def detect(text: str) -> str:
    if any(k in text for k in INSULT):
        return "insult"
    if any(k in text for k in INVITE):
        return "invite"
    if any(k in text for k in REFUSE):
        return "refuse"
    if any(k in text for k in ASK):
        return "ask"
    if any(k in text for k in REQUEST):
        return "request"
    return "statement"


def inverted(text: str, kind: str) -> list[str]:
    return [w for w in OPPOSITE.get(kind, ()) if w in text]
