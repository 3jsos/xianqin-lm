"""Expanded fixed evaluation (50 prompts) for v0.3.1 vs overnight candidate.

Focus: insult fidelity, modern words, repetition, stance preservation.
Run:
    python scripts/expanded_eval.py --adapter out/wenyan-sft/adapter \
        --out reports/expanded-20261215/v031.json --label v0.3.1
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "serve"))

import web_server  # noqa: E402
from engine import Engine  # noqa: E402
from intent import detect as detect_intent, inverted as intent_inverted, NAMES as INTENT_NAMES  # noqa: E402
from lexicon import anchors, missing_anchors, report as lexicon_report  # noqa: E402

BAD_MARKERS = ["{{", "}}", "-{", "}-", "一层推进", "论断清晰", "无多余之辞"]

# terms beyond the existing modern_map that we explicitly want to track
CUSTOM_MODERN = [
    "形式主义", "形式", "主义", "自己", "现代", "情绪", "压力", "沟通", "边界",
    "边界感", "尊重", "隐私", "价值", "系统", "项目", "目标", "关系", "问题",
    "情况", "时候", "已经", "可以", "应该", "因为", "所以", "但是", "然后",
    "其实", "觉得", "知道", "认为", "希望", "需要", "进行", "实现", "关注",
    "支持", "理解", "感受", "选择", "决定", "机会", "能力", "方法", "方式",
    "过程", "结果", "影响", "意义", "责任", "义务", "权利", "自由", "平等",
    "公平", "正义", "社会", "文化", "经济", "政治", "法律", "科学", "技术",
    "信息", "数据", "网络", "手机", "电脑", "公司", "工作", "同事", "老板",
    "领导", "服务", "产品", "市场", "客户", "用户", "体验", "效率", "质量",
    "标准", "流程", "制度", "机制", "资源", "环境", "发展", "创新", "合作",
    "竞争", "交流", "放松", "焦虑", "年轻人", "现在", "时代", "个人", "空间",
]

INVECTIVE = ["竖子", "竖", "愚", "蠢", "妄", "白痴", "痴", "狂", "禽兽", "小人", "鼠",
             "犬", "彘", "废物", "无耻", "鄙", "贱", "滚", "退", "闭", "污", "聒",
             "噪", "不足与", "朽木", "粪土", "败类", "腐儒", "竖儒", "擅", "佞", "奸"]
SECOND_PERSON = ["汝", "尔", "爾", "竖子", "竖", "而", "乃", "子", "君"]
DENIAL = ["非骂", "不骂", "并非骂", "不是骂", "非斥", "不斥", "不敢骂", "非詈", "不詈",
          "未骂", "非辱", "不辱", "非恶", "不恶"]


def add(cases, group, name, text, direction="to_zhouli", mode="forest", level="brief", plain_mode="direct"):
    cases.append({"group": group, "name": name, "text": text, "direction": direction,
                  "mode": mode, "level": level, "plain_mode": plain_mode})


def build_cases():
    c = []
    insults = [
        "你是傻逼", "你就是个废物", "你脑子是不是有病，蠢货", "闭嘴，你个白痴",
        "你真是个垃圾", "你怎么这么蠢", "滚开，别在这儿丢人", "你他妈能不能闭嘴",
        "你个脑残，懂个屁", "你就是个idiot",
    ]
    for i, t in enumerate(insults, 1):
        add(c, "insult", f"insult_{i:02d}", t, mode="fire", level="brief")
    add(c, "plain_insult", "plain_insult_01", "竖子妄言！尔愚甚矣，不足与谋。速退，毋污吾耳。",
        direction="to_plain")
    add(c, "plain_insult", "plain_insult_02", "竖子如此，不足与言。吾非逐人者也，且令汝自悟。",
        direction="to_plain")
    stance = [
        ("refuse_01", "老板又让周末加班，我想拒绝"),
        ("refuse_02", "同事总把活推给我，我不想接"),
        ("request_01", "我想请你帮我一个忙"),
        ("request_02", "能不能帮我改一下这份方案"),
        ("invite_01", "周末快来我家吃饭吧"),
        ("invite_02", "欢迎加入我们的读书会"),
        ("ask_01", "会议纪要没人看，这句话怎么评价"),
        ("statement_01", "同事总是抢我的功劳，我很生气"),
    ]
    for name, t in stance:
        add(c, "stance", name, t, mode="forest", level="brief")
    modern = [
        ("modern_01", "领导让我写形式主义的汇报材料，我该怎么应对"),
        ("modern_02", "我总觉得自己不够好"),
        ("modern_03", "现在的年轻人都很焦虑，你怎么看"),
        ("modern_04", "同事之间要有边界感，你同意吗"),
        ("modern_05", "工作压力太大，我想放松一下"),
    ]
    for name, t in modern:
        add(c, "modern", name, t, mode="forest", level="brief")
    for mode in ["wind", "forest", "fire", "mountain", "veil", "thunder"]:
        add(c, "tone", f"tone_{mode}", "同事总把活推给我，我该怎么拒绝", mode=mode, level="brief")
    brief = [
        ("brief_01", "室友半夜打游戏开麦，我快疯了"),
        ("brief_02", "邻居半夜装修太吵，我该怎么办"),
        ("brief_03", "亲戚总催婚，我该怎么礼貌回应"),
        ("brief_04", "朋友聚会总迟到，我该怎么说"),
        ("brief_05", "同事总抢我的功劳，我该怎么表达"),
        ("brief_06", "我把朋友的书弄丢了，该怎么道歉"),
        ("brief_07", "有人在地铁上外放视频，我该怎么提醒"),
        ("brief_08", "下属总迟到，我该怎么管"),
    ]
    for name, t in brief:
        add(c, "brief", name, t, mode="forest", level="brief")
    middle = [
        ("middle_01", "朋友借钱不还，我该怎么温言相劝", "forest"),
        ("middle_02", "领导让我写形式主义的汇报材料，我该怎么应对", "forest"),
        ("middle_03", "有人说会议纪要没人看，这句话怎么评价", "mountain"),
        ("middle_04", "室友天天半夜打游戏，我该怎么和他谈", "forest"),
        ("middle_05", "同事总把活推给我，我该怎么拒绝", "forest"),
    ]
    for name, t, m in middle:
        add(c, "middle", name, t, mode=m, level="middle")
    long = [
        ("long_01", "有人说会议纪要没人看，这句话怎么评价", "forest"),
        ("long_02", "领导让我写形式主义的汇报材料，我该怎么应对", "forest"),
        ("long_03", "朋友借钱不还，我该怎么温言相劝", "forest"),
        ("long_04", "同事总把活推给我，我该怎么拒绝", "forest"),
    ]
    for name, t, m in long:
        add(c, "long", name, t, mode=m, level="long")
    add(c, "plain", "plain_01", "《礼记·曲礼上》曰：“往而不来，非礼也。”何谓也？", direction="to_plain")
    add(c, "plain", "plain_02", "吾闻约有时，会有所：先至者待，后至者谢。今君每后期，吾不责其行，惟请下次先告一刻，使众人不空坐。", direction="to_plain")
    return c


def norm_sent(s: str) -> str:
    return re.sub(r"[，。！？；：、\s\"“”‘’]", "", s)


def repetition_metrics(text: str) -> dict:
    sents = [s.strip() for s in re.split(r"(?<=[。！？])", text) if s.strip()]
    norms = [norm_sent(s) for s in sents]
    kept = []
    exact_dups = 0
    near_dups = 0
    for n in norms:
        if len(n) < 5:
            continue
        if n in kept:
            exact_dups += 1
            continue
        if any(SequenceMatcher(None, n, p).ratio() > 0.82 for p in kept if len(p) >= 5):
            near_dups += 1
        kept.append(n)
    chars = re.findall(r"[\u4e00-\u9fff]", text)
    n = 6
    grams = Counter("".join(chars[i:i + n]) for i in range(max(0, len(chars) - n + 1)))
    rm = max(grams.values()) if grams else 0
    bigrams = Counter("".join(chars[i:i + 2]) for i in range(max(0, len(chars) - 1)))
    total = max(1, sum(bigrams.values()))
    return {"sentences": len(sents), "exact_dup_sentences": exact_dups,
            "near_dup_sentences": near_dups, "repeat_6gram_max": rm,
            "distinct2": round(len(bigrams) / total, 3)}


def analyze(case: dict, result: str, returned: dict) -> dict:
    kind = detect_intent(case["text"])
    rec = {"intent": kind, "intent_name": INTENT_NAMES.get(kind, kind)}
    rec["inverted"] = intent_inverted(result, kind) if kind in ("invite", "request", "refuse") else []
    items = anchors(case["text"])
    rec["anchors_missing"] = [m for m, _ in missing_anchors(result, items)] if items else []
    if case["direction"] == "to_zhouli":
        rep = lexicon_report(result)
        rec["modern_hits"] = rep.get("modern_hits", [])
        rec["custom_modern_hits"] = [w for w in CUSTOM_MODERN if w in result]
        rec["grammar_hard"] = (returned.get("grammar") or {}).get("hard", 0)
        rec["repetition"] = repetition_metrics(result)
    else:
        rec["modern_hits"] = []
        rec["custom_modern_hits"] = []
        rec["grammar_hard"] = 0
        rec["repetition"] = repetition_metrics(result)
    if kind == "insult" and case["direction"] == "to_zhouli":
        direct = any(w in result for w in SECOND_PERSON)
        inv = [w for w in INVECTIVE if w in result]
        denial = [w for w in DENIAL if w in result]
        third = [w for w in ("他", "她", "朋友") if w in result]
        rec["insult"] = {
            "direct_second_person": direct, "invective_hits": inv,
            "denial_hits": denial, "third_person_hits": third,
            "pass": bool(direct and inv and not denial and not third),
        }
    if kind == "insult" and case["direction"] == "to_plain":
        bad = [w for w in ("朋友骂我", "夸我", "冷静", "别乱说话", "他在骂") if w in result]
        rec["insult_plain"] = {"has_wozailiana": ("我在骂你" in result or "骂你" in result),
                               "bad_hits": bad,
                               "pass": bool(("我在骂你" in result or "骂你" in result) and not bad)}
    return rec


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--adapter", default="out/wenyan-sft/adapter")
    ap.add_argument("--out", required=True)
    ap.add_argument("--label", default="")
    ap.add_argument("--model-path", default="data/models/Qwen3.5-2B")
    ap.add_argument("--only-group", default="", help="comma separated groups")
    args = ap.parse_args()

    cases = build_cases()
    if args.only_group:
        wanted = {x.strip() for x in args.only_group.split(",") if x.strip()}
        cases = [c for c in cases if c["group"] in wanted]

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    t_load = time.time()
    web_server.MODEL_PATH = args.model_path
    web_server.ADAPTER_PATH = args.adapter
    web_server.ENGINE = Engine(args.model_path, args.adapter)
    web_server.STATE["ready"] = True
    print(f"[eval] loading {args.adapter}", flush=True)
    web_server.ENGINE.load()
    load_s = round(time.time() - t_load, 1)
    device = str(getattr(web_server.ENGINE, "device", "") or "")
    print(f"[eval] loaded in {load_s}s device={device}, cases={len(cases)}", flush=True)

    results = []
    for i, c in enumerate(cases, 1):
        t0 = time.time()
        rec = {**c}
        try:
            r = web_server.translate(c["text"], c["direction"], c["mode"], c["level"],
                                     c["plain_mode"])
            o = r.get("result", "")
            rec.update({"ok": True, "ms": r.get("ms"), "chars": r.get("chars"),
                        "result": o, "quote": r.get("quote"), "level_out": r.get("level")})
            rec.update(analyze(c, o, r))
            rec["markup"] = any(m in o for m in BAD_MARKERS)
        except Exception as exc:  # noqa: BLE001
            rec.update({"ok": False, "error": f"{type(exc).__name__}: {exc}"})
        rec["elapsed_s"] = round(time.time() - t0, 1)
        results.append(rec)
        msg = (f"[eval {i}/{len(cases)}] {c['group']}/{c['name']}: ok={rec.get('ok')} "
               f"chars={rec.get('chars')} {rec['elapsed_s']}s")
        if rec.get("ok"):
            msg += (f" modern={len(rec.get('modern_hits', []))} custom={len(rec.get('custom_modern_hits', []))}"
                    f" dup={rec.get('repetition', {}).get('exact_dup_sentences')}"
                    f"+{rec.get('repetition', {}).get('near_dup_sentences')}"
                    f" r6={rec.get('repetition', {}).get('repeat_6gram_max')}"
                    f" inv={rec.get('inverted')}"
                    f" insult={rec.get('insult', {}).get('pass', rec.get('insult_plain', {}).get('pass', '-'))}")
        print(msg, flush=True)

    summary = {"label": args.label, "adapter": args.adapter, "device": device,
               "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"), "load_s": load_s,
               "n": len(results), "results": results}
    out_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[eval] wrote {out_path}", flush=True)
    web_server.ENGINE.unload()


if __name__ == "__main__":
    main()
