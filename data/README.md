# 数据来源与许可

## 传世典籍（data/clean/passages.jsonl）

- 来源：中文维基文库（<https://zh.wikisource.org>），经 MediaWiki API 抓取；
- 许可：**CC BY-SA 3.0**（继承维基文库）；
- 范围：先秦两汉 96 部，约 668 万字（经、史、子、集与出土文献释文）；
- 处理：去模板/脚注、简体化、按书切章、年代标注。

## 出土文献（data/raw/archaic.jsonl，已 gitignore）

- 金文 22 器、清华简、睡虎地秦简、郭店楚简；
- 来源为公开整理本，仅用于研究性训练，不再分发原文；
- 如需复现，运行 `src/add_archaic.py` 并自备文本。

## 引文库（data/lexicon/）

- `sanli_quotes.json`：三礼（周礼/仪礼/礼记）短句，逐条标注书名与篇名；
- `sishu_quotes.json`：四书五经短句，逐条在语料中核对过出处；
- `topic_index.json`：92 个生活/工作情景到三礼短句的索引；
- 以上均为原文节引，许可随原典（CC BY-SA 3.0）。

## 不入库的内容

| 路径 | 原因 |
| --- | --- |
| data/models/ | Qwen3.5-2B 基座，约 4.5 GB，请按 README 自行下载 |
| out/ | CPT/SFT adapter 与 checkpoint，体积大且可复现 |
| data/clean/books/ | 分书全文，130 MB，可由脚本重建 |
| data/clean/passages.jsonl | 合并语料 29 MB，可由 build_corpus.py 重建 |
| tools/cloudflared.exe | 二进制，按需下载 |

## 引用要求

若使用本仓库的语料或引文库，请同时遵守 CC BY-SA 3.0，并注明来源为中文维基文库。
