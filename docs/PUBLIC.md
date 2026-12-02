# 有限地放到公网：推荐方案

目标：**只让指定的人用**，不把 8770 直接暴露在公网，也不在路由器上开端口。

推荐组合：**Cloudflare Tunnel（不出网口）＋ Cloudflare Access（邮箱白名单）＋ 应用令牌**。

```
使用者浏览器
   │  HTTPS + 邮箱验证码
   ▼
Cloudflare Access（只放行指定邮箱）
   │  隧道（出站连接，无需开端口）
   ▼
cloudflared ──► 127.0.0.1:8770（本机服务，带 --token）
```

## 一、先决条件

- 一个域名，托管在 Cloudflare（免费套餐即可）；
- 本机装 [cloudflared](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/)；
- 服务用 `--host 127.0.0.1` 启动（不要 0.0.0.0），只让隧道访问。

```bat
python serve\web_server.py --port 8770 --token 你的随机串
```

## 二、建隧道（一次性）

```bat
cloudflared tunnel login
cloudflared tunnel create zhouli
cloudflared tunnel route dns zhouli zhouli.example.com
```

`%USERPROFILE%\.cloudflared\config.yml`：

```yaml
tunnel: zhouli
credentials-file: C:\Users\你的用户名\.cloudflared\<tunnel-id>.json
ingress:
  - hostname: zhouli.example.com
    service: http://127.0.0.1:8770
  - service: http_status:404
```

运行：

```bat
cloudflared tunnel run zhouli
```

## 三、加身份门（关键）

Cloudflare Zero Trust 控制台 → **Access → Applications → Add an application → Self-hosted**：

1. 域名填 `zhouli.example.com`；
2. Policy：`Allow`，条件 `Emails` 填入允许的邮箱（可多个），或 `Emails ending in @yourcompany.com`；
3. 登录方式选 **One-time PIN**（邮箱验证码，零配置）或 Google/GitHub；
4. 会话时长设 8–24 小时，强制重新验证。

效果：没有白名单邮箱的人连登录页都过不去，根本到不了模型。

## 四、再加一层应用令牌（可选但建议）

即使 Access 被绕过，`/api/*` 仍要 Bearer：

```bat
curl -H "Authorization: Bearer 你的随机串" https://zhouli.example.com/api/translate ...
```

浏览器访问 `https://zhouli.example.com/?token=你的随机串`，前端会自动带上。

## 五、限流与容量

- 服务端已有：每 IP 每分钟 30 次、全局单请求锁（同时只跑一个，其余返回 503“模型正忙”）；
- 再在 Cloudflare 加一条 **WAF Rate Limiting**：路径 `/api/*`，阈值 20 次/分钟，动作 Block 60 秒；
- 8GB 单卡，一次生成 20–60 秒，**适合 3–5 人低频使用**，不适合公开排队；
- 页面写清“本地 2B，可能跑题或偏短”，管理预期。

## 六、控制台不要公开

`/console` 也在 Access 保护下；更稳妥的做法：

- 给 console 单独建一个 Access 应用，只允许你自己的邮箱；
- 或在 Nginx/Cloudflare 规则里直接 404 掉 `/console`，本机用时走 `127.0.0.1:8770/console`。

## 七、备选方案

| 方案 | 优点 | 缺点 |
| --- | --- | --- |
| Tailscale（非 Funnel） | 端到端加密、只对成员可见、零公网暴露 | 对方要装客户端 |
| ngrok + Basic Auth | 五分钟可用 | 免费域名随机、流量经第三方、限速 |
| VPS + Nginx 反代 + Basic Auth + Let's Encrypt | 完全可控 | 要维护服务器与证书 |
| Cloudflare Tunnel + Access（本文） | 不开端口、有身份门、免费 | 依赖 Cloudflare、需域名 |

不推荐：路由器端口映射 + 裸 HTTP。令牌会明文过网，且没有身份门。

## 八、监控与撤销

- 控制台“最近请求”看频率与耗时；
- `cloudflared tunnel run` 的日志看连接；
- 撤销某人：Access 策略里删邮箱，立即生效；
- 全站撤销：停隧道、换 `--token` 重启；
- 发现滥用：Cloudflare 后台一键关掉该 hostname。

## 九、没有域名时的试用：Quick Tunnel

Cloudflare 的临时隧道不需要账号和域名，适合先验证通路：

`at
tools\cloudflared.exe tunnel --url http://127.0.0.1:8770 --no-autoupdate
`

输出里会出现 https://xxxx.trycloudflare.com。这个地址是**公网可达**的，所以：

1. 默认 PUBLIC_OPEN=False，从隧道访问 /api/* 会直接 403；
2. 在本机控制台点「开启公网」，才放行；点「关闭公网」立即恢复 403；
3. 同时建议加 --token，形成“公网开关 + 令牌”两道。

临时隧道重启即换地址，且没有邮箱白名单；正式给指定的人用，仍应走前面的
Named Tunnel + Access。

## 十、控制台里的两个开关

| 开关 | 作用 | 影响 |
| --- | --- | --- |
| 停止模型 / 启动模型 | 释放或重新加载 LLM | 停止后显存释放，问礼返回“模型已关闭”；网页仍在 |
| 开启公网 / 关闭公网 | 是否允许非本机 Host 访问 | 关闭时隧道地址一律 403；本机控制台不受影响 |

这两个开关都不需要重启进程。真正要停整个服务，用「关闭模型服务」。

## 十一、检查清单

- [ ] 服务只监听 `127.0.0.1`
- [ ] `--token` 是随机串（≥16 字符）
- [ ] Access 白名单只含需要的人
- [ ] `/console` 已单独保护或屏蔽
- [ ] Cloudflare 限流规则已加
- [ ] 页面写明模型能力与延迟

## 十二、本次实测记录（2026-12-01）

- 代理下载 `cloudflared 2026.11.2` 到 `tools/cloudflared.exe`（GitHub 直连多次 EOF，走本地代理 7897 成功）；
- 启动：`tools\cloudflared.exe tunnel --url http://127.0.0.1:8770 --no-autoupdate --protocol http2`；
- 分配地址：`https://might-floppy-surveys-beaches.trycloudflare.com`（临时，重启即变）；
- 默认公网关闭：隧道访问 `/`、`/api/health` 均 **403**；
- 本机控制台点「开启公网」后：`/` 与 `/api/health` 均 **200**；
- 再点「关闭公网」：恢复 **403**。

停止隧道：

```powershell
Stop-Process -Name cloudflared -Force
```

或直接关掉 cloudflared 窗口。要长期、可白名单，仍按第一～三节做 Named Tunnel + Access。
