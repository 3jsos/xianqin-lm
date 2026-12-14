# 模型与易用性体检（2026-12-14）

## 0. 结论

- **模型还有明显的优化空间**，而且最大问题不在“参数不够大”，而在**训练数据与评测**：
  任务型 SFT 只有 156 组唯一场景、长文本（400/800 字）几乎没有训练样本、
  语料里还残留维基模板标记（已在清洗层修掉，但已发布的 adapter 训练于清洗之前）。
- **易用性已经从“要会训练”降到“能直接跑”**（公开 Release 带 adapter；CUDA/MPS/CPU 自动选择），
  但第一次使用仍要装 Python、下约 9 GB 的依赖与模型、并手动处理国内 HuggingFace 访问。
  本次已补上一键准备脚本、镜像支持、自动下载 adapter、macOS/Linux 启动脚本。

## 1. 现状（可量化）

| 项 | 现状 |
| --- | --- |
| 基座 | Qwen3.5-2B，1.88B 参数 |
| 训练 | 4-bit QLoRA，r=64；CPT 4.32M tokens；SFT 累计 9,676 条（含典籍回放） |
| 语料 | 96 部，清洗后约 **665 万字**、69,113 段；年代加权后约 928 万字 |
| 唯一任务场景 | **156 组**：文言 24 + 六辞气 72 + 保主体 36 + 斥责 24 |
| 验证困惑度 | base 25.69 → SFT-v2 25.49（8×512 blocks） |
| 文风指标（v2） | 问礼现代助词 0.0/千字；语料二元组覆盖 0.69；distinct-2 0.93 |
| 硬件 | RTX 4060 Ti 8GB；推理自动选 CUDA/MPS/CPU；训练仅支持 CUDA 4-bit |
| 速度（本机冒烟） | 片言 2.2s/61 字；善哉问 13.8s/246 字；大哉问 33.4s/1019 字 |
| 运行依赖 | torch、transformers≥5、peft、accelerate、sentencepiece、requests |

### 本次冒烟测试（2026-12-14，v0.3.1 adapter）

| 档位/辞气 | 结果 | 观察到的问题 |
| --- | --- | --- |
| 片言/风 | 61 字，2.2s | 偏短；内容基本切题 |
| 善哉问/林 | 246 字，13.8s | 偏短；**输出中出现 `{{*|…}}` 维基模板标记** |
| 大哉问/林 | 1019 字，33.4s | 超过 800 字；多处模板标记；有重复堆叠倾向 |

引文选择也有可改进处：相同主题原先会在 8 条候选里随机挑，有时丢掉人工核对的短句；
已改为优先 `score=100` 的精选短句，再做有限随机。

## 2. 优化空间（按性价比排序）

| 优先级 | 问题 | 证据 | 建议 | 预期收益 | 成本 |
| --- | --- | --- | --- | --- | --- |
| **P0** | 语料残留维基标记 | 2,098/69,113 段 passages 含 `{{…}}`/`-{…}-`；基础 SFT 126 行、tone 32、preserve 12、insult 12 行受影响 | 已修 `build_corpus.py` 清洗器、加 `clean_markup.py`、生成端 `sanitize` 兜底；**重训 SFT** 才能让权重本身干净 | 消除模板乱码，提升可信度 | 清洗 5 分钟 + 重训约 30–40 分钟 |
| **P0** | 长文训练样本缺失 | SFT 360° 全是短文本，seq 320；产品要求 400/800 字；现在靠续写两三次拼接 | 编 200–500 条 400–800 字、三段式、带三礼/四书引文的长文 SFT；在 ≥24GB 卡或云 GPU 上 seq 768–1024 训练 | 长文结构、逻辑、长度稳定性会有量级改善 | 人工/合成数据 1–2 天 + 云 GPU 几小时 |
| **P1** | 唯一场景只有 156 组 | 每个 tone 12 组、insult 24 组、preserve 36 组；靠重复 4–6 次撑训练 | 扩到 800–2000 组（LLM 先起草、人工筛选，保持文言与立场）；每个 tone ≥60 组 | 降低跑题、模板化，提升观点贴合 | 1 周众包/合成 |
| **P1** | CPT 预算偏低 | CPT 4.32M tokens；加权语料约 928 万字 ≈ 9M+ tokens，现预算只覆盖约一半 | 先用当前数据把 budget 提到 10–15M tokens 或 2–3 epoch，观察 ppl/人工评价；配合 seq 512 | 文言句法与用词更稳，可能带来最显著的文风提升 | 8GB 卡约 4–6 小时；云端 1–2 小时 |
| **P1** | 评测不完整 | 现有 ppl/文风来自早期 adapter；六辞气、三档篇幅、斥责保真、引文准确率全无系统评测 | 建 60–120 条固定 prompts 的回归集（含 6 tone × 3 档 × 主题），定义自动指标 + 人工 rubric；每次训练后自动跑 | 让每次优化可比较，防止退化 | 1 天 |
| **P1** | 2B 能力上限 | 长文跑题、局部复读、立场偶尔反转；Qwen3.5-2B 约 1.88B | 若硬件允许，试 Qwen3.5-4B 系列 4-bit QLoRA（≥16GB 推理显存/24GB 训练显存）；或先用更大模型做蒸馏数据再训练 2B | 语义保真与结构显著提升 | 需更大显存/云 GPU |
| **P2** | 推理速度 | Windows 缺 `flash-linear-attention`/`causal_conv1d`，走参考实现；长文 30–70s | Linux/WSL 安装优化核；试 vLLM/SGLang（CUDA）、MLX（Apple）、llama.cpp/GGUF（CPU/跨平台）；对外提供 CPU 版量化 | 首次门槛与体验大幅改善 | 1–2 天集成 |
| **P2** | 解码与产品 | 重复、长度不稳、引文贴合一般、无流式输出 | 加 no-repeat-ngram / 更好 repetition penalty；引文选句已改；UI 做 SSE 流式输出；长文队列优化 | 体验更顺 | 1–2 天 |
| **P2** | 文档与数据版本 | `MODEL_CARD` 旧数据（SFT 9,152、80–120 字限制等）、README 曾指向 v0.3.0 | 本次已同步到 v0.3.1 与当前模块；后续每版更新 | 降低误解 | 低 |

### 关于数据清洗的补充

本次清洗共修改 **2,098 段 passages**（`{{*|…}}` 维基注释、`-{…}-` 繁简转换标记、残缺片段）、
**126 行基础 SFT**、32 行 tone、12 行 preserve、12 行 insult。
`data/clean/passages.jsonl` 已从 6,677,195 字降到 6,650,631 字。
已发布的 v0.3.1 adapter 是在清洗前训练的，因此输出仍可能带模板标记（已由 `sanitize` 兜底过滤）；
**下一次重训应当使用清洗后的数据**，这是性价比最高的一步。

## 3. 让别人使用：现状与本轮改进

### 现在别人怎么用

| 场景 | 方式 |
| --- | --- |
| Windows 本机 | 双击 `启动.bat`（首次自动装依赖 + 下基座 + 下 adapter；静默启动；打开 8770） |
| macOS | 双击 `start.command`（脚本创建 `.venv` 并调用 `bootstrap.py`） |
| Linux | `bash start.sh` |
| 程序调用 | `POST http://127.0.0.1:8770/api/translate` 或 OpenAI 兼容 `/v1/chat/completions` |
| 给同事/伙伴 | 控制台开公网 / 局域网 `--host 0.0.0.0 --token`，见 `docs/SHARE.md`、`docs/PUBLIC.md` |

### 本轮已落地的易用性改进

1. **`bootstrap.py`**：一条命令完成依赖、基座模型、已训练 adapter 的检查与下载；幂等，可重复运行；
2. **`src/fetch_adapter.py`**：自动从 GitHub Release 取最新 adapter 并解压到 `out/wenyan-sft/adapter`；
   有 API 限流时回退到已知直链；也支持 `--url` / `--tag`；
3. **模型镜像支持**：`src/download_model.py --endpoint https://hf-mirror.com` 或 `HF_ENDPOINT` 环境变量；
4. **macOS/Linux 启动脚本**：`start.sh`、`start.command`；Windows `启动.bat` / `打开控制台.bat` / `共享启动.bat` 统一调用 bootstrap；
5. **依赖拆分**：`requirements.txt`（推理最小集）、`requirements-train.txt`（CUDA 训练 + bitsandbytes）、`requirements-data.txt`（抓取/清洗）；
6. **健康接口** `/api/health` 与控制台显示设备（cuda/mps/cpu）和 adapter 路径，方便确认是否真的在 GPU/MPS 上跑；
7. **引文选择**：优先人工核对过的短句，不再在全部候选中随机；
8. **生成端**：`sanitize` 清除维基模板/转换标记。

### 仍然存在的门槛与建议

- **首次下载约 9 GB**（依赖 4.6 GB + 基座 4.6 GB + adapter 154 MB），国内还需要镜像或 ModelScope；
  可以在发布中提供 GGUF/CPU 版本，或做云端托管演示（但 2B 在 GPU 上才有可接受速度）。
- **没有托管网页版**：所有用户都要本地 Python；如果只是给朋友试用，最省事是你在有 GPU 的机器上跑好，
  用控制台的公网隧道 + 令牌分享。
- **没有 Docker / 一键安装包**：方案已具备（bootstrap + release），可后续加 Dockerfile 或 Windows 绿色包；
  Docker 体积大，且 CPU 推理较慢，优先级低于流式与 GGUF。
- **CPU 与 Mac**：Mac M4 16GB 已验证可推理（需用最新代码与 adapter）；Windows 无flash kernel 时较慢。
- **训练者门槛**：训练仅支持 NVIDIA CUDA 4-bit，Apple Silicon 不能本地训练；需要云卡。

## 4. 建议路线（按顺序）

1. **先重训 SFT**（当前清洗后的数据，约 30–40 分钟）→ 消除 `{{…}}` 模板泄漏；
2. **建回归评测集 + 自动指标**（60–120 prompts）→ 固定基线，后续每次训练可比较；
3. **扩任务种子到 800+ 组，并补 400/800 字长文 SFT** → 预期质量最大的一步；用云 GPU 为佳；
4. **CPT 增量到 10–15M tokens / 尝试 seq 512** → 风格与句法稳定性；
5. **推理端优化**：Linux/WSL 装 flash-linear-attention；CUDA 可试 vLLM；Apple 试 MLX；CPU 用户提供 GGUF；
6. **产品体验**：流式输出、长度/重复控制、更贴合主题的引文检索；
7. 如质量仍不足，再考虑 4B 级基座（取决于显存与预算）。

## 5. 复现与本轮验证

```bash
python bootstrap.py --check          # 报告依赖/基座/adapter 是否就绪
python src/fetch_adapter.py --check  # 解析最新 release asset 地址
python src/download_model.py Qwen/Qwen3.5-2B data/models/Qwen3.5-2B --list --endpoint https://hf-mirror.com
python src/clean_markup.py           # 清理已有数据中的维基标记
python -m py_compile bootstrap.py src/download_model.py src/fetch_adapter.py serve/web_server.py
```

服务器：`python serve/web_server.py --port 8770`（或 `启动.bat` / `start.command`）。
健康检查：`GET /api/health` 返回 `status`、`device`、`adapter`。
