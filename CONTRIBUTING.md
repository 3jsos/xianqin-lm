# 贡献指南

## 提交前

1. Python 代码保持 3.10+ 可运行，不引入重型依赖；
2. 新增引文必须能在 `data/clean/passages.jsonl` 中检索到，禁止编造出处；
3. 前端改动请在 `web/` 下自测（本机 `python serve/web_server.py --port 8770`）；
4. 不要提交 `data/models/`、`out/`、`tools/cloudflared.exe` 等大文件。

## 提交信息

采用 Conventional Commits 风格：

```
feat(serve): 大哉问自动续写至 800 字
fix(web): 控制台隧道按钮状态
docs(grammar): 补充主语频次统计
data(lexicon): 新增 12 条四书五经短句
```

## 引文规范

- 三礼引文用《周礼》《仪礼》《礼记》＋篇名，四书五经用《论语》《孟子》《大学》《中庸》《诗经》《尚书》《周易》《左传》；
- 短句 4–12 字，须为原文节引，不得改动字句；
- 新增引文请同时在 `data/lexicon/` 对应 JSON 中登记 topics。

## 语料与许可

提交语料相关改动即表示同意以 CC BY-SA 3.0 分发该部分内容；代码部分为 MIT。
