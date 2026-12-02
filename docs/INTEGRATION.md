# 接入「合乎周礼」（zhouli-translator）

本目录训练出的模型是标准 OpenAI Chat Completions 形状，因此原仓库只需改一处 base URL，
即可把线上 DeepSeek 换成本地模型；提示词、模式、长度、释义逻辑都保留不变。

## 1. 启动本地模型服务

网页版（推荐，同时提供 UI 和 OpenAI 接口）：

```bash
python serve/web_server.py --port 8770 --open
```

只想要纯 API：

```bash
python serve/api_server.py \
  --model-path data/models/Qwen2.5-1.5B-Instruct \
  --adapter out/sft-lora/adapter \
  --port 8765
```

自检：

```bash
curl http://127.0.0.1:8765/health
curl http://127.0.0.1:8765/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{"messages":[{"role":"user","content":"用合乎周礼的腔调说：今天加班到十点"}],"max_tokens":300}'
```

## 2. 修改原仓库一行

`app/api/translate/route.ts` 第 666 行附近：

```diff
-      const response = await fetch("https://api.deepseek.com/chat/completions", {
+      const baseUrl = process.env.ZHOULI_BASE_URL ?? "https://api.deepseek.com";
+      const response = await fetch(`${baseUrl}/chat/completions`, {
         method: "POST",
         headers: {
           Authorization: `Bearer ${apiKey}`,
```

其余代码不用动：`DEEPSEEK_MODEL` 已经通过环境变量读取（第 917 行），
`DEEPSEEK_API_KEY` 只是占位。

## 3. 环境变量

```env
# .env.local
DEEPSEEK_API_KEY=local
DEEPSEEK_MODEL=xianqin-2stage
ZHOULI_BASE_URL=http://127.0.0.1:8765/v1
MAX_OUTPUT_TOKENS=720
```

## 4. 注意事项

- **首字延迟**：RTX 4060 Ti 8GB 上，1.5B + LoRA（bf16）约 45–70 token/s；
  默认 720 token 上限可能触发原仓库 45 秒超时。建议 `MAX_OUTPUT_TOKENS=360`，
  或把 `AbortSignal.timeout(45_000)` 调到 90 秒。
- **上下文**：本地模型训练序列 512，长输入（释礼最多 900 字）会被截断；
  产品里建议问礼 300 字以内照常使用，释礼长文改用云端。
- **安全护栏**：原仓库提示词里的安全与视角规则仍在 system prompt 中生效；
  但 1.5B 模型的服从性弱于 DeepSeek，发布前应跑 `scripts/run-zhouli-batch.mjs`
  做回归，重点看人称归属和伪经典出处两项。
- **并发**：单卡单请求；多用户场景需要排队（服务端已加进程内锁）。

## 5. 只想要「先秦文风」写作接口

若不做周礼改写、只想调用文风模型：

```bash
curl http://127.0.0.1:8765/v1/chat/completions -H "Content-Type: application/json" -d '{
  "messages":[
    {"role":"system","content":"你是先秦两汉文言的作者。行文务求文法纯正，不用白话，不加解释。"},
    {"role":"user","content":"以《孟子》的文法，论义利之辨。"}
  ],
  "max_tokens":260
}'
```
