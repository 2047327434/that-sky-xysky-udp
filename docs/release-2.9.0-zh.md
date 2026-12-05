# Skyline Admin Console 2.9.0 发布说明

发布日期：2026-12-06

本版本新增「启动器账号」登录链路：玩家在启动器里用账号密码登录，服务端校验后通过官方会话接口下发会话，游戏客户端再以该会话作为登录凭据进入。

## 新增

### 启动器账号

- 后台新增「玩家中心 → 启动器账号」（`/admin/launcher`）：发放、停用/启用、重置密码、删除。
- 数据存在独立库 `ADMIN_STATE_DB`：
  - `launcher_accounts`：账号、密码哈希、绑定玩家、别名、状态、最近登录
  - `launcher_codes`：一次性登录 code（120 秒）
- 公开登录端点：
  - `GET/POST /launcher/oauth_signin`：账号密码登录页（签名 nonce 防 CSRF，按 IP 5 分钟 8 次限流）
  - `GET /launcher/oauth_redirect?code=`：消费 code → 官方建会话 → 返回 `{id, token, alias, expires_at}`
- 桥接动作：
  - `launcher-session`：生成 32 位十六进制令牌，调用官方 `sessionRepository.createSession`
  - `session-delete`：按 `sha256(token)` 删除单条会话（官方 `api.database`）

### 扩展登录类型（`plugins/launcher-auth.js`）

- 注册 `POST /account/auth/login`，但**只接管 `type` 为 `Twitch` 或 `Launcher`** 的请求。
- 令牌能对应到真实会话时才接管并返回官方结构的登录响应（`authinfo` / `session` / `resource_list` / `external_links` / `player_badge_type`）。
- 令牌无效、过期或用户为空时 `next()`，交回官方处理，`Local`、`Huawei`、`Steam` 等路径不受影响。

### 文档

- 新增 [launcher-zh.md](launcher-zh.md)：链路图、端点契约、表结构、壳侧改动清单、部署要求、验证命令、排障表。

## 需要知道的两个细节

1. **官方 `createSession` 会自己哈希令牌**：桥接层必须传原始令牌，否则会变成双重哈希，客户端登录返回 401。
2. **redirect 的 code 只能消费一次**：WebView 自动跟随 302 时那次请求就拿到了 JSON；壳里拦截后再拉取也只能取一次，测试脚本「先自动跟随再手动 GET」会看到 400，属预期。

## 部署要求

启动器壳的登录 URL 是 `https://`，后台必须有 HTTPS 入口：

```nginx
location /launcher/ {
    proxy_pass https://127.0.0.1:8443;
    proxy_ssl_verify off;
    proxy_set_header Host $http_host;
    proxy_set_header X-Forwarded-Proto https;
}
```

`/admin/`、`/static/` 也需要能到后台；游戏流量（`/account/*`、WebSocket）不受影响。

## 验证结果（服务端）

- 外网 HTTPS 全链路：登录页 200 → 提交 302 → 跟随得到 `{id, alias, token}` → `POST /account/auth/login` `type=Twitch` 返回 200，`authinfo.user` 正确、`session` 等于令牌、`resource_list` 47 项。
- 未知令牌走 `Twitch` 类型：回落到官方处理，返回 `{"result":"not_found"}`，不存在越权登录。
- `type: Local` 仍走官方路径，返回 32 位会话，未被插件影响。
- code 重复使用返回 400；伪造 nonce 返回 400；错误密码提示正常。

## 升级步骤

```bash
git pull
sudo install -m 640 plugins/launcher-auth.js /opt/xysky/plugins/launcher-auth.js
sudo ./plugins/install.sh          # 全量安装插件（会重启账号服务）
sudo systemctl restart xysky-admin
```

## 已知限制

- 壳（客户端）侧的 URL 与账号类型改动不在本仓库，需要按 `docs/launcher-zh.md` 的「壳侧需要的改动」自行修改并重新打包。
- Steam 绑定仍未实现，需要 Steam Web API publisher key。
- 实测现有服务端 `type: Local` 登录不校验 `sig` / `device_key`，拿到玩家 `auth_key` 即可登录该账号；这是服务端既有行为，建议后续版本收敛，并确保 `auth_key` 不外泄。
