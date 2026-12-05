# 启动器账号登录（中文）

本页说明「启动器自有账号」这一整套登录链路：玩家在启动器里用账号密码登录，服务端校验后通过官方会话接口下发一次会话，游戏客户端再以该会话作为凭据进入。

适用于自研客户端壳（如基于 Canvas 思路的壳），不适用于原版客户端。

## 为什么不是官方 Huawei 登录

官方 `oauth_signin` 的 `redirect_uri` 属于官方 AGC 客户端，私服收不到 code。要用网页 OAuth 必须自备 AGC 客户端与密钥。启动器账号不依赖第三方，凭据完全由本服务端签发。

## 链路

```text
启动器（壳）
  │ 1. 打开 https://<host>/launcher/oauth_signin?type=Launcher&token=<device>
  ▼
Admin（Flask，8443，经 nginx 443 暴露）
  │ 2. 登录页：用户名 + 密码
  │ 3. 校验通过 → 生成一次性 code（120 秒）→ 302 /launcher/oauth_redirect?code=…
  ▼
Admin
  │ 4. 消费 code → 调桥接 launcher-session → 官方 sessionRepository.createSession
  │ 5. 返回 JSON：{"id","token","alias","expires_at"}
  ▼
启动器
  │ 6. 把 token 注入客户端账号层（SystemAccountClientInfo）
  ▼
游戏客户端 → POST /account/auth/login  {"type":"Twitch","key":"<token>"}
  ▼
插件 launcher-auth.js
  │ 7. 令牌能查到官方会话 → 按官方登录响应回包（authinfo / session / resource_list）
  │ 8. 令牌查不到 → 交回官方处理，不影响其它登录方式
```

## 服务端端点

### `GET /launcher/oauth_signin`

参数：

| 参数 | 说明 |
| --- | --- |
| `type` | 登录类型，固定 `Launcher`，仅用于展示与签名载荷 |
| `token` | 设备标识（可选），会原样放进签名 nonce |

返回登录页 HTML。表单带签名 nonce（15 分钟有效），用于防 CSRF。

### `POST /launcher/oauth_signin`

表单字段：`nonce`、`username`、`password`。

- 每 IP 5 分钟内最多 8 次尝试
- 失败返回同一页面并提示「账号或密码错误」
- 成功 302 到 `/launcher/oauth_redirect?code=…`

### `GET /launcher/oauth_redirect?code=…`

成功：

```json
{
  "id": "<user_id>",
  "token": "<32 位十六进制会话令牌>",
  "alias": "<别名>",
  "expires_at": 1797098276
}
```

失败：

```json
{"error": "code 无效或已过期"}
```

code 一次性，使用后立即失效；过期 120 秒。

> 只有第一次请求会拿到 JSON。若客户端或 WebView 自动跟随 302，那次自动请求就会消耗 code 并拿到 JSON；壳里拦截跳转后再自己拉取也同样只能取一次。测试脚本如果“先让 urllib 跟随、再手动 GET”，会看到 400，这是预期行为。

## 数据表（`ADMIN_STATE_DB`）

```sql
launcher_accounts(
  account_id INTEGER PRIMARY KEY AUTOINCREMENT,
  username TEXT NOT NULL UNIQUE,
  password_hash TEXT NOT NULL,
  user_id TEXT NOT NULL,
  alias TEXT NOT NULL DEFAULT '',
  enabled INTEGER NOT NULL DEFAULT 1,
  created_at INTEGER NOT NULL,
  last_login_at INTEGER
)

launcher_codes(
  code TEXT PRIMARY KEY,
  user_id TEXT NOT NULL,
  alias TEXT NOT NULL DEFAULT '',
  device TEXT NOT NULL DEFAULT '',
  expires_at INTEGER NOT NULL,
  used_at INTEGER
)
```

建表在 `ensure_launcher_schema()`，应用启动时执行。表在独立库，不碰主库。

## 后台使用

「玩家中心 → 启动器账号」：

- 新建：启动器账号 + 初始密码（≥6 位）+ 玩家 ID（必须存在）+ 可选别名
- 停用 / 启用：停用后无法登录，记录保留
- 重置密码
- 删除

## 桥接动作

| 动作 | 参数 | 行为 |
| --- | --- | --- |
| `launcher-session` | `userId`, `ttlDays`(1–90, 默认 7) | 生成 32 位十六进制令牌，调用官方 `sessionRepository.createSession`，返回 `{token, expiresAt}` |
| `session-delete` | `userId`, `token` | 按 `sha256(token)` 删除单条会话（`api.database`，官方 live 连接） |

### 关键细节：`createSession` 会再哈希一次

官方 `createSession` 内部对传入值做 SHA-256，库里存的是 `sha256(传入值)`。所以：

- 桥接层必须传**原始令牌**
- 客户端随后带原始令牌访问，服务端哈希后匹配
- 手工清理时要用 `sha256(原始令牌)` 去比对 `sessions.session_token`
- 传 `sha256(原始)` 会变成双重哈希，登录 401

## 扩展登录类型

`plugins/launcher-auth.js` 注册 `POST /account/auth/login`，但**只接管两种 type**：

```text
Twitch   ← 客户端枚举里存在、本服不可用，用来承载启动器令牌
Launcher ← 便于脚本与自测
```

处理逻辑：

1. 从 `key` / `signature` / `session` / 头部 `x-session-token` 取令牌
2. 用官方 `sessionRepository.getSessionByToken` 查会话（先原文，再 SHA-256）
3. 查不到、已过期、或用户为空 → `next()`，交回官方处理
4. 查到 → 返回官方结构的登录响应：

```json
{
  "authinfo": {"user": "...", "device": "...", "key": "...", "recovery_token": "..."},
  "session": "<令牌>",
  "resource_list": ["device_capabilities", "userdata", "..."],
  "external_links": [],
  "player_badge_type": -1
}
```

因此 `Local`、`Huawei`、`Steam` 等官方登录路径不受影响。

## 壳侧需要的改动

| 位置 | 改动 |
| --- | --- |
| `WebLogin.getLoginUrl()` | `/account/auth/oauth_signin` → `/launcher/oauth_signin` |
| `WebLogin.getRedirectUrl()` | `/account/auth/oauth_redirect` → `/launcher/oauth_redirect` |
| `BuildConfig.SKY_SERVER_HOSTNAME` | 指向 `yuhanghome.icu` |
| 账号类型 | 使用 `kSystemAccountType_Twitch`，使登录请求带 `type: "Twitch"` |
| 解析响应 | 必须从 JSON 取到 `id`，`token` 取不到时回退 `signature`，另取 `alias` |

壳里 `WebLogin` 的判定逻辑是：拦截跳转到 redirect URL 后，自己用 HTTP 拉一次该地址，把响应体当 JSON 解析；`id` 为空即判定登录失败。所以返回必须是 JSON，不能是 HTML 页面。

## 部署要求

启动器壳里的登录 URL 写死 `https://`，所以后台必须能通过 HTTPS 访问：

```nginx
location /launcher/ {
    proxy_pass https://127.0.0.1:8443;
    proxy_ssl_verify off;
    proxy_set_header Host $http_host;
    proxy_set_header X-Forwarded-Proto https;
}
```

同时 `/admin/`、`/static/` 也要能到后台。游戏流量（`/account/*`、WebSocket）仍走原入口，不受影响。

## 验证步骤

```bash
# 1. 后台建账号后，走一遍登录拿 code
curl -s "https://yuhanghome.icu/launcher/oauth_signin?type=Launcher&token=test" -c /tmp/c.txt

# 2. 用返回的 code 换令牌（code 需在上一步表单提交后从 Location 取）
curl -s "https://yuhanghome.icu/launcher/oauth_redirect?code=<code>"

# 3. 用令牌模拟客户端登录
curl -s -X POST https://yuhanghome.icu/account/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"type":"Twitch","key":"<token>"}'
# 期望：authinfo.user 为绑定玩家，session 等于传入令牌
```

## 安全边界

- 启动器账号密码只存在独立库，使用 werkzeug 哈希
- 不向客户端下发 `auth_key`、`recovery_token` 以外的长期密钥：`authinfo.key` 是官方登录响应本来就带的内容，不是启动器新增泄露面
- 令牌有效期默认 7 天，可在后台删除账号或调用 `session-delete` 立即失效
- 登录尝试按 IP 限流；表单带签名 nonce 防 CSRF
- **已知风险（与本功能无关，属服务端既有行为）**：实测 `POST /account/auth/login` 的 `type: Local` 不校验 `sig` / `device_key`，只要拿到某玩家的 `auth_key` 就能登录该账号。部署时应确保 `auth_key` 不外泄，后续版本建议收敛该校验。

## 排障

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| 登录页提示账号或密码错误 | 账号不存在、已停用或密码错 | 后台核对状态 |
| 登录页提示尝试过于频繁 | 同 IP 5 分钟内超过 8 次 | 等待或换网络 |
| redirect 返回 400 | code 过期、已使用、或不存在 | 重新登录一次 |
| redirect 返回 502 | 桥接不可用或玩家不存在 | 检查 admin-bridge 与玩家 ID |
| 客户端仍报登录失败 | 壳未改 URL / 未用 Twitch 类型 / 未解析 JSON | 对照「壳侧需要的改动」 |
| 令牌能登录但很快失效 | 后台删除了账号或会话被 revoke | 重新登录 |
