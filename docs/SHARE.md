# 把服务给指定的人用

三种做法，按“省事程度”排。**无论哪种，都先加令牌**。

## 0. 先加令牌

```bat
python serve\web_server.py --host 0.0.0.0 --port 8770 --token 你的随机串
```

或双击 `共享启动.bat 你的随机串`（脚本会把令牌写进启动参数）。

令牌生效后：

- 浏览器打开 `http://<地址>:8770/?token=你的随机串`；
- 页面里的请求会自动带上；
- 直接调接口要带 `Authorization: Bearer 你的随机串`。

> 令牌只是“防误用”，不是加密。公网务必配 HTTPS（见第 3 节）。

## 1. 同一局域网（最快）

1. 在服务机上查 IP：

   ```bat
   ipconfig
   ```

   取 `IPv4 地址`，例如 `192.168.1.23`。

2. 放行端口（管理员 PowerShell，只需一次）：

   ```powershell
   New-NetFirewallRule -DisplayName "zhouli 8770" -Direction Inbound -Protocol TCP -LocalPort 8770 -Action Allow
   ```

3. 启动：

   ```bat
   python serve\web_server.py --host 0.0.0.0 --port 8770 --token 你的随机串
   ```

4. 把 `http://192.168.1.23:8770/?token=你的随机串` 发给对方。

对方和你在同一个 Wi-Fi/路由器下即可；跨网段、公司网络常被隔离，此时用第 2 或第 3 种。

## 2. 异地但可信的人（推荐 Tailscale）

1. 双方装 [Tailscale](https://tailscale.com/)，登录同一账号（或你分享节点）。
2. 服务机启动时仍用 `--host 0.0.0.0`（或 Tailscale IP）。
3. 对方用 `http://<你的 Tailscale IP>:8770/?token=...` 访问。

优点：不暴露公网、自带加密、无需改路由器。ZeroTier 同理。

## 3. 公网访问（需要 HTTPS）

### 3.1 Cloudflare Tunnel（免费、不用开端口）

```bat
cloudflared tunnel --url http://127.0.0.1:8770
```

把输出的 `https://xxxx.trycloudflare.com/?token=...` 发给对方。临时域名，重启即变；
长期用命名隧道绑定自己的域名。

### 3.2 ngrok

```bat
ngrok http 8770
```

同样把 `https://...ngrok-free.app/?token=...` 发出去。

### 3.3 自己有服务器：Nginx 反代 + 证书

```nginx
server {
    listen 443 ssl;
    server_name zhouli.example.com;
    ssl_certificate     /etc/letsencrypt/live/zhouli.example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/zhouli.example.com/privkey.pem;

    location / {
        proxy_pass http://127.0.0.1:8770;
        proxy_set_header Host $host;
        proxy_read_timeout 300s;
    }
}
```

再把 `--host 127.0.0.1` 收回本机，只让 Nginx 对外。

## 4. 接口用法（给程序调用）

```bash
curl -H "Authorization: Bearer 你的随机串" ^
     -H "Content-Type: application/json" ^
     -d "{\"text\":\"老板又让周末加班\",\"direction\":\"to_zhouli\",\"mode\":\"forest\"}" ^
     http://127.0.0.1:8770/api/translate
```

OpenAI 兼容端点（给现成客户端用）：

```bash
curl -H "Authorization: Bearer 你的随机串" -H "Content-Type: application/json" ^
  -d "{\"messages\":[{\"role\":\"user\",\"content\":\"老板又让周末加班\"}]}" ^
  http://127.0.0.1:8770/v1/chat/completions
```

## 5. 控制台

`http://<地址>:8770/console`，同样要令牌。可以看：模型是否就绪、平均耗时、最近 50 次请求、
每次引了哪句《周礼》，还能直接跑一条测试。

**不要把 `/console` 直接暴露到公网**；如必须，用 Nginx 给它单独加 Basic Auth。

## 6. 安全与容量

- 令牌用随机串（`python -c "import secrets;print(secrets.token_urlsafe(16))"`），不要用 `123456`；
- 服务端已有每 IP 每分钟 30 次的限流；
- 单卡 8GB，**一次只跑一个请求**最稳，多人同时用会排队变慢；
- 想撤销访问：换 `--token` 重启，或关掉端口/隧道；
- 日志里有请求时间与耗时，异常调用能看出来。

## 7. 关闭共享

- 关掉 `--host 0.0.0.0`，改回默认 `127.0.0.1`；
- 删除防火墙规则：

  ```powershell
  Remove-NetFirewallRule -DisplayName "zhouli 8770"
  ```

- 停掉 cloudflared/ngrok 进程。
