# 先秦文言模型（xianqin-lm）

参考 [`Aspirin0000/zhouli-translator`](https://github.com/Aspirin0000/zhouli-translator) 的产品形态，
用先秦两汉典籍训练一个**写先秦文言**的模型：年代加权继续预训练 + 文言指令微调，
最后以网页与 OpenAI 兼容接口提供「问礼 / 释礼」。

```
Wikisource API ─► 传世典籍 91 部 + 出土文献 4 种 ─► 96 部 / 665 万字（清洗后）
                                      │  年代加权（西周6 > 春秋3 > 战国1.8 > 秦汉1）
                                      ▼
                    CPT 4.32M tokens（Qwen3.5-2B，4-bit QLoRA）
                                      ▼
      SFT：5,952 条典籍仿写 + 六辞气 1,832 + 保主体 960 + 斥责 1,160（扩样后）
                                      ▼
      网页（问礼/释礼/六辞气/三档篇幅/引三礼） + OpenAI 兼容接口
```

## 一键启动（给不写代码的人）

| 系统 | 操作 |
| --- | --- |
| Windows | 双击 **`启动.bat`** |
| macOS | 双击 **`start.command`** |
| Linux | `bash start.sh` |

首次运行会自动：安装 Python 依赖（约 4.6 GB）、下载 Qwen3.5-2B 基座（约 4.6 GB）、下载已训练的 adapter（154 MB）。
之后只需 30–60 秒加载模型，浏览器打开 <http://127.0.0.1:8770>：问礼（现代话 → 先秦文言）、
释礼（文言 → 人话），六辞气、三篇幅、礼帖导出。

- 推理自动选择设备：NVIDIA CUDA（bf16）/ Apple Silicon MPS（float16）/ CPU（float32）；
- 不需要 bitsandbytes，也不需要自己训练；
- 国内访问 HuggingFace 较慢时，可先设置镜像再启动（Windows 在命令行 `set HF_ENDPOINT=https://hf-mirror.com`，
  macOS/Linux 用 `HF_ENDPOINT=https://hf-mirror.com bash start.sh`），或用 ModelScope 下载基座到 `data/models/Qwen3.5-2B`。

手动方式：

```bash
pip install -r requirements.txt
python bootstrap.py          # 装依赖 + 基座 + adapter（幂等，可重复运行）
python serve/web_server.py --port 8770 --open
```

接口与配置见 [`docs/WEB.md`](docs/WEB.md)，共享给别人用见 [`docs/SHARE.md`](docs/SHARE.md) 与
[`docs/PUBLIC.md`](docs/PUBLIC.md)。


## 功能

**六辞气**（《孙子·军争》取象）：疾如风、徐如林、侵掠如火、不动如山、难知如阴、动如雷震；
鼠标悬停或选中时，右侧显示一句白话说明。

**三档篇幅**：片言（约100字，一段）、善哉问（约400字，两段）、大哉问（约800字，三至四段，
不足 760 字自动续写）。

**引文**：按主题从三礼（周礼/仪礼/礼记）短句索引中选一句，嵌入论证；大哉问再加一句
四书五经（论语/孟子/大学/中庸/诗经/尚书/周易/左传）作比。

**控制台** `/console`：打开前端、启停隧道、启停模型、开关公网、关闭服务、最近请求与引经记录。

**共享**：`--host 0.0.0.0 --token` 局域网访问；公网隧道 + 公网开关 + 令牌三重控制。
见 [docs/SHARE.md](docs/SHARE.md) 与 [docs/PUBLIC.md](docs/PUBLIC.md)。

## 仓库结构（新增）

```
data/seed/     文言种子、六辞气种子、保主体三元组
data/lexicon/  说文参照字表、现代名词映射、三礼短句、四书五经短句、主题索引
docs/          TONES.md（六辞气）/ SUBJECT.md（主语）/ RHETORIC.md（赋比兴）/ PUBLIC.md
```


## 直接使用已训练的 adapter

不想自己训练，可直接使用已发布的 LoRA 权重（约 154 MB），最新为 **v0.3.1**（含斥责 SFT）：

- Releases：<https://github.com/3jsos/xianqin-lm/releases>
- 自动下载安装：`python src/fetch_adapter.py`（解压到 `out/wenyan-sft/adapter`）

手动：

```bash
# 下载 v0.3.1 的 adapter_qwen35_2b_wenyan_v3_1.zip
unzip adapter_qwen35_2b_wenyan_v3_1.zip -d out/wenyan-sft/adapter
python serve/web_server.py --port 8770 --open
```

Mac（Apple Silicon）无需 CUDA：`serve/engine.py` 会自动选择 `mps` + `float16`，
LoRA 推理不依赖 bitsandbytes；2B 模型在 16 GB 内存上可运行。

## 训练 / 复现

训练需要 NVIDIA CUDA（bitsandbytes 不支持 Apple MPS）：

```bash
pip install -r requirements-train.txt     # 训练额外依赖
# 语料抓取/重建另需：pip install -r requirements-data.txt

# 1) 语料
python src/wikisource_scraper.py        # 91 部传世典籍（维基文库 API）
python src/add_archaic.py               # 金文 22 器、清华简、睡虎地、郭店
python src/build_corpus.py              # 年代标注 + 权重 + 按书切分
python src/build_sft.py --style-rows 2400 --seed-repeat 24

# 2) 两阶段训练（RTX 4060 Ti 8GB 实测：CPT ≈ 118 min，SFT ≈ 40 min）
python train/train_cpt_fast.py --model-path data/models/Qwen3.5-2B \
  --token-budget 4000000 --seq-len 256 --accum 4 --lr 2e-4 --out out/wenyan-cpt

python train/train_sft_fast.py --model-path data/models/Qwen3.5-2B \
  --init-adapter out/wenyan-cpt/adapter --seq-len 320 --lr 5e-5 --out out/wenyan-sft

# 3) 增量 SFT（六辞气 / 保主体 / 斥责；v0.3.1 的 adapter 依次叠加了这三轮）
python src/build_tone_sft.py
python train/train_sft_fast.py --model-path data/models/Qwen3.5-2B \
  --init-adapter out/wenyan-sft/adapter --data data/clean/tone_sft.jsonl \
  --seq-len 320 --lr 3e-5 --epochs 1 --out out/wenyan-sft-tone
python src/build_preserve_sft.py       # 再用 preserve_sft.jsonl 训练一轮
python src/build_insult_sft.py         # 再用 insult_sft.jsonl 训练一轮

# 4) 评估
python eval/generate.py --adapter out/wenyan-sft/adapter --out reports/samples_v2.json
python eval/eval_style.py --adapter out/wenyan-sft/adapter \
  --samples reports/samples_v2.json --label sft_v2
```

基座下载：`python src/download_model.py Qwen/Qwen3.5-2B data/models/Qwen3.5-2B`
（国内可加 `--endpoint https://hf-mirror.com`）。

## 两周语法规范

以**西周+春秋 76.5 万字**为绝对参考，统计虚词、代词、否定词与句法格式（按每部书取中位数），
写成 [docs/GRAMMAR.md](docs/GRAMMAR.md)；生成后用 serve/grammar.py 检查
“你/他/的/了/被/们/这/那/吗”等晚出形式，命中则重试。统计表见
[reports/grammar_stats.md](reports/grammar_stats.md)。

## 结果

见 [`reports/REPORT.md`](reports/REPORT.md)：

| 指标 | v1（1.5B，白话） | v2（Qwen3.5-2B，文言） |
| --- | --- | --- |
| 问礼现代助词/千字 | 62.8 | **0.0** |
| 问礼语料二元组覆盖率 | 0.38 | **0.69** |
| 文言写作覆盖率 | 0.92（背诵原文） | 0.82（更多自拟） |

## 目录

```
bootstrap.py / start.sh / start.command / 启动.bat   一键环境准备与启动
src/       抓取（维基文库）、出土文献、清洗与年代加权、SFT 构建、模型/adapter 下载
train/     CPT/SFT 快速训练循环（Trainer 在此卡上慢 5 倍，已弃用）、基准脚本
eval/      生成样例、文风指标、快速困惑度
serve/     OpenAI 兼容服务 + 网页服务 + 提示词
web/       前端（无框架，单页）+ 控制台
docs/      DATA / GRAMMAR / SUBJECT / RHETORIC / TONES / MODEL_CARD / WEB / SHARE / PUBLIC / INTEGRATION / REVIEW
reports/   训练日志、样例、评估 JSON、REPORT.md
```

## 已知优化空间

- **数据规模偏小**：任务型 SFT 唯一场景原为 156 组，2026-12-15 斥责扩到 43 组后为 175 组（文言 24 / 六辞气 72 / 保主体 36 / 斥责 43），仍大量靠重复；长文本（400/800 字）几乎没有训练样本。
- **训练预算偏低**：CPT 仅 4.32M tokens，约等于语料的一遍偏少；4-bit QLoRA + seq 256/320 是 8GB 卡的折中。
- **模型上限**：Qwen3.5-2B（1.88B）在长文结构、立场保持、引文贴合上仍有明显上限。
- **评测不完整**：现有 ppl / 文风指标基于早期 adapter，尚未覆盖六辞气、三档篇幅、斥责保真与引文准确率。

更完整的体检、优先级与实验建议见 [`docs/REVIEW.md`](docs/REVIEW.md)。

## 数据来源与合规

感谢 ctext.org（中国哲学书电子化计划）提供的先秦两汉文献检索与校对参考。

## 许可

- 代码：MIT。
- 语料：中文维基文库，CC BY-SA 3.0。
- 基座：Qwen3.5-2B，遵循其许可。
