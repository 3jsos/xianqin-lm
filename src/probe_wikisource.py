import json
import urllib.parse

import requests

API = "https://zh.wikisource.org/w/api.php"
UA = {"User-Agent": "xianqin-lm-research/1.0 (academic corpus build; local)"}

TITLES = """論語 孟子 禮記 荀子 孝經 說苑 春秋繁露 韓詩外傳 大戴禮記 白虎通 新書 新序 法言 中論
孔子家語 潛夫論 論衡 太玄經 風俗通義 孔叢子 申鑒 忠經 素書 新語 獨斷 蔡中郎集
墨子 莊子 道德經 列子 鶡冠子 文子 列仙傳 鬻子 老子河上公章句
韓非子 商君書 申不害 慎子 諫逐客書 管子 公孫龍子
孫子兵法 吳子 六韜 司馬法 尉繚子 三略
海島算經 九章算術 孫子算經 周髀算經
淮南子 呂氏春秋 鬼谷子 尹文子 鄧析子
史記 春秋左傳 逸周書 國語 晏子春秋 吳越春秋 越絕書 戰國策 鹽鐵論 列女傳 春秋穀梁傳 春秋公羊傳
漢書 前漢紀 東觀漢記 後漢書 竹書紀年 穆天子傳 古三墳 燕丹子 西京雜記
詩經 尚書 周易 周禮 楚辭 儀禮 山海經 焦氏易林 京氏易傳 詩說
說文解字 爾雅 釋名 方言 急就篇
黃帝內經 難經 傷寒論 金匱要略
郭店 馬王堆""".split()

def chunk(seq, n):
    for i in range(0, len(seq), n):
        yield seq[i:i + n]

found, missing, redirects = {}, [], {}
for part in chunk(TITLES, 40):
    params = {
        "action": "query", "titles": "|".join(part), "redirects": 1,
        "format": "json", "formatversion": "2",
    }
    r = requests.get(API, params=params, headers=UA, timeout=30)
    data = r.json()
    for rd in data.get("query", {}).get("redirects", []):
        redirects[rd["from"]] = rd["to"]
    norm = {n["from"]: n["to"] for n in data.get("query", {}).get("normalized", [])}
    pages = {p["title"]: p for p in data.get("query", {}).get("pages", [])}
    for t in part:
        real = redirects.get(t, norm.get(t, t))
        p = pages.get(real)
        if p and "missing" not in p:
            found[t] = real
        else:
            missing.append(t)

print(f"found {len(found)} / {len(TITLES)}")
for k, v in found.items():
    if k != v:
        print(f"  redirect {k} -> {v}")
print("missing:", missing)
json.dump({"found": found, "missing": missing}, open("data/raw/wikisource_registry.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)
