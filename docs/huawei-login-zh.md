# 华为账号登录与绑定（中文）

本文说明 XYSky 账号服务的华为登录链路，以及本仓库 `plugins/account-link.js` 提供的「已有账号绑定华为」能力。文中区分两件事：

- **官方能力**：登录、建号、网页 OAuth 由 XYSky 自带，配置在 `config/oauth.yml`。
- **本仓库插件**：游戏内绑定接口官方未实现，由 `account-link.js` 补齐（仅 Huawei）。

## 三条路径

| 路径 | 入口 | 说明 | 由谁提供 |
| --- | --- | --- | --- |
| 客户端 HMS 登录 | `/account/auth/login`、`/account/auth/create` | 游戏内直接用华为账号登录，请求带华为凭据 | 官方 |
| 网页 OAuth | `/account/auth/oauth_signin?type=Huawei` → `/account/auth/oauth_redirect` | WebView 打开华为授权页，回调只做身份验证 | 官方 |
| 游戏内绑定 | `POST /account/link_external` | 把华为账号绑到已有账号上 | 本仓库插件 |

## 官方登录与建号规则

以下行为来自官方文档 `docs/zh/oauth/README.md`：

- `type: Local` 的登录在找不到账号时会直接在 `/login` 里创建账号。
- 其它类型（含 Huawei）找不到账号时返回 `{ "result": "not_found" }`，客户端需要再调 `/account/auth/create`。
- 走 `/account/auth/create` 时带华为凭据，会把绑定写入 `users_binds`。
- 之后同一个华为 `player_id` 再登录，会按绑定反查回同一个账号。

因此「用华为账号登录」本身不需要额外插件；插件只解决「已有本地账号补绑华为」。

## 配置

`config/oauth.yml`：

```yaml
huawei:
  enabled: true
  clientId: "105091411"
  clientSecret: ""
  scope: "openid profile"
  authorizeUrl: "https://oauth-login.cloud.huawei.com/oauth2/v3/authorize"
  tokenUrl: "https://oauth-login.cloud.huawei.com/oauth2/v3/token"
  redirectUri: "https://live.radiance.thatgamecompany.com/account/auth/oauth_redirect"
  returnUrl: ""
  timeoutMs: 5000
```

| 键 | 说明 |
| --- | --- |
| `enabled` | 关闭时网页 OAuth 两个端点返回 503 |
| `clientId` | 默认 `105091411`，与官方 0.35.6 抓包一致 |
| `clientSecret` | 抓包里没有；使用自有 AGC 客户端时从 AppGallery Connect 复制 |
| `redirectUri` | 默认官方回调，私服收不到 code；要接收自己的回调必须和 `clientId`、`clientSecret` 一起换 |
| `returnUrl` | 结果页深链模板，支持 `{user_id}`、`{player_id}`、`{alias}` |
| `timeoutMs` | 换取 token 的超时时间 |

> `clientId` 与 `redirectUri` 必须属于同一个 AGC 客户端。只改 `redirectUri` 不换 `clientId` 会报 1101 / 20023。

## 游戏内绑定接口

### 端点

```text
POST /account/link_external
```

### 请求

请求头由客户端自带，插件据此确认身份：

```text
user-id:         <当前账号 user_id>
x-user-id:       <同上>
x-session-id:    <会话 ID>
session:         <会话令牌>
x-session-token: <同上>
content-type:    application/json
```

请求体：

```json
{
  "external_account_type": "Huawei",
  "player_id": "<华为 openid，等于 id_token 的 sub>",
  "signature": "<华为 id_token>",
  "alias": "<可选昵称>"
}
```

### 响应

成功：

```json
{ "result": "ok", "binds": [{ "type": "Huawei", "external_id": "...", "alias": "...", "bound_at": 1796490314 }] }
```

失败（HTTP 200）：

```json
{ "error": "该华为账号已绑定其他玩家" }
```

### 与未实现路由的区别

rc5 官方未实现该路径，未知路由统一返回：

```text
HTTP/1.1 201 Created
{"error":"Not found"}
```

客户端拿到这个响应就提示「尝试绑定时发生服务器错误」。插件接管后，同样请求会进入校验链，失败原因会明确写在 `error` 中。

## 安全校验链

按顺序执行，任一步失败即返回错误，不写库：

1. **会话校验**：用官方 `api.db.sessionRepository.getSessionByToken` 按令牌查询；明文查不到再用 SHA-256 查一次；检查 `expires_at`；会话用户必须与请求体一致。
2. **类型限制**：只接受 `external_account_type = "Huawei"`。
3. **验签**：从 `https://oauth-login.cloud.huawei.com/oauth2/v3/certs` 取 JWKS（缓存 1 小时，遇到未知 `kid` 强制刷新），校验 `alg=RS256`、`kid`、RSA 签名。
4. **声明校验**：`iss` 必须是 `https://accounts.huawei.com`，`aud` 必须包含 `105091411`，`exp` 未过期。
5. **身份一致**：请求体 `player_id` 必须等于 `id_token` 的 `sub`。
6. **冲突检测**：该华为 `external_id` 已绑定其它玩家 → 拒绝；本账号已绑定不同的华为账号 → 拒绝。
7. **写入**：读 `userBindRepository.getUserBinds`，追加后 `saveUserBinds` 覆盖写回（官方接口，不直连数据库）。

插件不修改 `users.login_type`，也不下发会话；绑定只影响后续华为登录的反查结果。

## 部署

```bash
sudo install -m 640 plugins/account-link.js /opt/xysky/plugins/account-link.js
sudo systemctl restart sky-xysky
```

也可以直接运行仓库自带的安装脚本，它会备份后安装全部插件：

```bash
sudo ./plugins/install.sh
```

### 验证

启动日志应出现：

```text
[Plugins:HTTP] account-link -> POST /account/link_external
[Plugin:account-link] account-link enabled: Huawei bind via official userBindRepository
[Plugins] Load <N> Plugins
```

绑定成功的日志：

```text
[Plugin:account-link] account-link bound Huawei user=<user_id>
```

核对落库结果：

```bash
sqlite3 /opt/xysky/data/db/sky.db \
  "SELECT user_id, binds, updated_at FROM users_binds WHERE user_id='<user_id>';"
```

## 排障

| 返回 | 原因 | 处理 |
| --- | --- | --- |
| 缺少会话 | 请求头没有会话令牌 | 确认客户端已登录且带了 `x-session-token` |
| 会话无效 | 令牌不存在或与用户不匹配 | 让玩家重新登录后再试 |
| 会话已过期 | `expires_at` 已过 | 重新登录 |
| 仅支持华为账号绑定 | 传了 Steam 等其它类型 | 目前只实现 Huawei |
| 签名格式无效 / 签名校验失败 | `id_token` 被截断或被篡改 | 重新走一次华为登录 |
| 找不到签名公钥 | JWKS 中没有对应 `kid` | 检查服务器能否访问 `oauth-login.cloud.huawei.com` |
| 签发方不匹配 / 客户端 ID 不匹配 | `id_token` 不是给 `105091411` 签发的 | 确认 `clientId` 与客户端一致 |
| 凭据已过期 | `id_token` 超过有效期 | 客户端应使用新签发的 token |
| 该华为账号已绑定其他玩家 | 冲突保护 | 先确认归属，不要绕过 |
| 当前账号已绑定其他华为账号 | 一个账号只保留一条华为绑定 | 目前未提供解绑接口 |

## 已知限制

- **Steam 绑定未实现**：校验 Steam 票据需要 Steam Web API publisher key（对应游戏 AppID），没有 key 无法安全实现，因此不提供无校验的绑定。
- **解绑未实现**：`/account/unlink_external` 同样是官方未实现的路径，本插件不接管。
- **网页 OAuth 只做身份验证**：`/account/auth/oauth_redirect` 不会建号，也不会下发会话，玩家仍需回游戏内登录。
