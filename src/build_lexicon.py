"""Build a 说文解字 lexicon and a modern→classical noun mapping.

* shuowen headwords: lines of the form `字：训。从某…` in the 說文解字 text
* the mapping is hand-curated for the nouns that actually show up in the
  product's inputs (work, devices, social media, commerce, study…)
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLEAN = ROOT / "data" / "clean"
OUT = ROOT / "data" / "lexicon"
OUT.mkdir(parents=True, exist_ok=True)

HEAD = re.compile(r"^([\u3400-\u9FFF\uF900-\uFAFF])[:：]")

MODERN = {
    # work / time
    "老板": "主", "上司": "上", "领导": "上", "公司": "肆", "同事": "同列",
    "加班": "久役", "周末": "休沐", "假期": "休日", "工资": "禄", "薪水": "禄",
    "工作": "事", "项目": "工", "客户": "客", "需求": "求", "会议": "会",
    "纪要": "记注", "报告": "书", "方案": "计", "计划": "谋", "任务": "役",
    # devices / tech
    "手机": "掌中物", "电脑": "机", "网络": "网", "视频": "影", "软件": "器",
    "代码": "文", "程序": "法", "系统": "制", "数据": "数", "文件": "简",
    "屏幕": "屏", "游戏": "戏", "直播": "观", "账号": "名籍", "密码": "符",
    # social / commerce
    "点一赞": "称善", "点个赞": "称善", "点赞": "称善", "只是": "惟", "还是": "抑或", "粉丝": "众", "评论": "议", "群": "众", "广告": "市贩之言",
    "快递": "信使", "驿站": "驿", "顾客": "客", "订单": "契", "退款": "还",
    "钱": "财", "借钱": "假贷", "还钱": "偿", "房租": "赁直", "房东": "主",
    "物业": "守", "中介": "牙", "合同": "契", "发票": "券",
    # study / exam
    "论文": "文", "考试": "试", "面试": "见", "简历": "状", "学位": "学",
    "大学": "太学", "老师": "师", "同学": "同门", "作业": "业",
    # transport / city
    "地铁": "车", "公交": "车", "高铁": "车", "飞机": "飞车", "打车": "乘车",
    "导航": "导", "停车": "驻车", "小区": "里", "城市": "邑",
    # body / life
    "减肥": "节食", "健身": "习劳", "医院": "医", "药": "药", "医生": "医",
    "疫苗": "药", "核酸": "验", "宿舍": "舍", "租房": "赁居", "搬家": "徙居",
    # feelings / events
    "演唱会": "乐会", "电影": "影戏", "综艺": "戏", "八卦": "传闻",
    "热搜": "众议", "流量": "众望", "网红": "众人所称",
    # extras
    "你们": "诸君", "我们": "吾辈", "咱们": "吾辈",
    "你": "君", "您": "君", "他们": "彼", "她们": "彼", "他": "彼", "她": "彼", "它": "彼",
    "的": "之", "了": "", "吗": "乎", "呢": "乎", "吧": "也", "啊": "",
    "星期四": "此日", "星期五": "此日", "星期六": "此日", "星期日": "此日",
    "星期天": "此日", "周一": "此日", "周二": "此日", "周三": "此日",
    "点心": "小食", "套餐": "膳", "优惠": "惠", "打折": "减价",
    "用户": "众人", "产品": "器", "功能": "用", "体验": "感", "反馈": "告",
    "平台": "台", "网站": "门", "网页": "简", "链接": "引", "图片": "图",
    "照片": "影", "邮件": "书", "短信": "简", "微信": "书", "外卖": "馈",
    "客服": "受命者", "运营": "治", "营销": "市", "品牌": "名", "版本": "本",
    "耳机": "掩耳之具", "经典": "经", "枢纽": "枢", "全貌": "全", "关键": "要",
    "结构": "体", "逻辑": "理", "概念": "名", "定义": "训", "分析": "析",
    "总结": "结", "建议": "谏", "状态": "势", "过程": "次", "目标": "志",
    "资源": "资", "能力": "能", "方法": "术", "方式": "方", "水平": "等",
    "质量": "质", "效率": "效", "压力": "迫", "问题": "难", "情况": "势", "结果": "效", "影响": "化", "机会": "时",
    "标准": "度", "规则": "制", "习惯": "习", "压力": "迫", "焦虑": "忧",
    "信息": "闻", "内容": "文", "版本": "本", "更新": "更", "设置": "立",
}

# words that must never survive in a 文言 answer
FORBID = list(MODERN.keys()) + ["的", "了", "吗", "呢", "吧", "啊"]


def main() -> None:
    text = (CLEAN / "books" / "说文解字.txt").read_text(encoding="utf-8", errors="ignore")
    chars = []
    for line in text.splitlines():
        m = HEAD.match(line.strip())
        if m:
            chars.append(m.group(1))
    chars = sorted(set(chars))
    (OUT / "shuowen_chars.txt").write_text("".join(chars), encoding="utf-8")
    (OUT / "modern_map.json").write_text(
        json.dumps({"modern_to_classical": MODERN, "forbid": FORBID},
                   ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{len(chars)} 说文 headwords -> {OUT/'shuowen_chars.txt'}")
    print(f"{len(MODERN)} modern nouns -> {OUT/'modern_map.json'}")


if __name__ == "__main__":
    main()
