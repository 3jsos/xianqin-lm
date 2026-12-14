# 凌晨优化计划（2026-12-15 01:00–08:00）— 本机拉满算力（方案 B）

用户选择：**B. 本机拉满算力**（不做 800 种子 / 长文 SFT，那两项需要数据与 24GB 云卡）。

## 为什么不是原计划的全量

- 800+ 种子、300–500 条长文数据目前不存在；7 小时从零写出高质量数据不现实。
- 本机 RTX 4060 Ti 8GB 实测：Qwen3.5-2B 4-bit + gradient checkpointing 在 seq 256 峰值已达 6.0–6.3GB；
  400/800 字长文需要 seq 1024–1280，本机必然 OOM。
- 现有清洗后的语料与 SFT 数据已就绪，**CPT 加量 + 清洗 SFT 重训**是 7 小时内最确定、可复现的优化。

## 时间表（自动执行，实际进度写 `reports/overnight-20261215/run.log`）

| 时间（预计） | 阶段 | 内容 | 预计耗时 |
| --- | --- | --- | --- |
| 01:00–01:03 | 预检/备份 | 记录 git/GPU/磁盘；停旧 web_server；备份 v0.3.1 到 `out/backups/20261215-before-overnight/` | ~2 分钟 |
| 01:03–05:00 | **CPT 8M budget** | 从干净语料重训 CPT（seq 256, accum 4, lr 2e-4, 4-bit LoRA r64）；实际约 8.6M tokens，按 4.32M/118.2min 实测约 3.9h；慢时 4.5–5h | 3.9–5h |
| 05:00–05:55 | **SFT 全链** | 新 CPT → base SFT（5,952 行）→ tone（1,832）→ preserve（960）→ insult（932），全程用**清洗后的数据** | 40–52 分钟 |
| 05:55–06:10 | **A/B 评测** | 5 条固定冒烟（片言/善哉问/大哉问/斥责/释礼）；v0.3.1 基线已提前跑好，只需跑新 adapter（约 3–4 分钟） | 5–10 分钟 |
| 06:10–06:25 | **打包/报告** | 候选 zip `release/adapter_qwen35_2b_wenyan_v3_2_candidate.zip`；写 `reports/overnight-20261215/SUMMARY.md` | 5–15 分钟 |
| 06:25–08:00 | 缓冲 | 若 CPT/训练偏慢则顺延；**不自动发布 release** | 缓冲 |

> 最坏情况：CPT 慢到 5.5h（05:30 后才结束）→ SFT 到 06:30 → 评测 06:40 → 报告 07:00，仍在窗口内。
> 若 CPT 超过 6h（脚本超时保护），会失败退出并留下日志，不破坏现有 adapter。

## 执行方式

主脚本：`scripts/overnight_20261215.py`（幂等：输出在 `out/overnight-20261215/`，不会覆盖 `out/wenyan-sft/adapter`）。

1. 01:00 由 Windows 计划任务 `xianqin-overnight-20261215` 启动 `pythonw.exe scripts/overnight_20261215.py`（隐藏窗口，日志落盘）。
2. 01:02 由 DSH 定时消息检查任务是否启动；没启动则手动拉起。
3. 08:05 由 DSH 定时消息读取结果并生成汇总；如果失败，按日志复跑失败阶段。

手动等价命令：

```powershell
cd C:\Users\JasonH\Documents\deepseek-harness\default-workspace\xianqin-lm
python scripts\overnight_20261215.py --dry-run   # 仅预检
python scripts\overnight_20261215.py             # 正式整夜流程
```

单独复跑某阶段（示例）：

```powershell
python train/train_cpt_fast.py --token-budget 8000000 --seq-len 256 --accum 4 --lr 2e-4 --out out/overnight-20261215/cpt
python train/train_sft_fast.py --init-adapter out/overnight-20261215/cpt/adapter --data data/clean/sft.jsonl --out out/overnight-20261215/sft-base --seq-len 320 --lr 5e-5
python scripts/overnight_eval.py --adapter out/overnight-20261215/final/adapter --out reports/overnight-20261215/eval-new.json --label overnight-v3.2-candidate
```

## 产物

- `out/overnight-20261215/cpt/`、`sft-base/`、`tone/`、`preserve/`、`final/adapter`
- `reports/overnight-20261215/run.log`、`cpt.log`、`sft-*.log`、`eval-old.json`、`eval-new.json`、`SUMMARY.md`
- `release/adapter_qwen35_2b_wenyan_v3_2_candidate.zip`（**仅候选，不上传 Release**）
- 备份：`out/backups/20261215-before-overnight/`

## 验收与回滚

- 生产 adapter `out/wenyan-sft/adapter`（v0.3.1）全程不被修改；备份存在可随时恢复。
- 新候选只有在人工看过 `eval-old.json` vs `eval-new.json` 后才能升级为 v0.3.2；本轮不自动改 GitHub Release。
- 通过标准（暂定）：5 条全部 `ok=true`、无 `{{`/`-{`/meta 泄漏；中/长文长度接近此前范围；人工读感不劣于 v0.3.1。
- 若 OOM/失败：保留 v0.3.1，查看 `reports/overnight-20261215/*.log`；可减少 `--token-budget` 或关闭占显存程序后重跑。

## 备注

- 需保持**接通电源、系统不睡眠**（当前交流待机超时=从不；直流 15 分钟）。
- 需保持 DSH 运行（08:05 的汇总消息需要它；Windows 计划任务本身不依赖 DSH）。
- 本机任务结束后，下一步才是：人工审数据 → 800 种子 + 400/800 字长文（云 24GB，约 30–60 分钟训练）。
