# Skyline Server

中文 · [English](README.md)

面向 **Sky: Children of the Light** 私服的开源服务端栈。本仓库 fork 自 [that-sky-project/that-sky-xysky-udp](https://github.com/that-sky-project/that-sky-xysky-udp)，并增加管理后台、HTTP/MOTD 代理、插件、部署示例和文档。

> **非官方项目。** 与 thatgamecompany 无关联、未获其背书或赞助。Sky: Children of the Light 是 thatgamecompany 的商标。请仅在你拥有合法授权的场景使用。本仓库不包含游戏资源、玩家数据、凭据或闭源二进制。

## 架构

![服务端架构](docs/server-architecture.svg)

| 组件 | 职责 |
| --- | --- |
| `src/` | ENet/UDP 实时房间服务：加入、关卡、移动、权威选举、QWD、游戏消息中继。 |
| `admin/` | Flask/Gunicorn 管理后台：玩家、举报、聊天归档、奖励、季节、监控。 |
| `motd-proxy/` | HTTP/WebSocket 反向代理：MOTD 替换、在线好友增强、账号聊天转发与归档。 |
| `plugins/` | 可选插件：聊天过滤、垃圾消息评分、连接日志、烛火倍率。 |
| `config/` | 账号服务与缓存示例配置。 |
| `deploy/` | systemd 单元与部署说明。 |
| `docs/` | 架构与运维文档。 |

账号服务 `sky-xysky` 是独立的闭源二进制，**不包含**在本仓库中。仓库只包含开源的 UDP 服务端及其配套服务。

## 功能

- 完整 UDP 房间生命周期：加入、关卡更新、移动、玩家传送、权威选举、断线。
- QWD 房间权威集成与独立模式。
- 管理后台：玩家管理、审核队列、举报、聊天归档、邮件、魔法道具、季节、MOTD、烛火倍率、监控与趋势。
- 账号聊天归档：最多保留 30 天，并在举报详情中展示被举报玩家近期消息。
- MOTD/HTTP 代理：在线好友与好友加入处理。
- 可选 Prometheus 指标端点。
- systemd 加固示例，仅放行必要写路径。

## 环境要求

- Node.js **>= 20**（推荐 Node.js 22 LTS）
- Python **>= 3.10**（管理后台推荐 3.12）
- SQLite 3
- 带 systemd 的 Linux（使用提供的单元时）
- 兼容的 Sky 客户端与你自己的游戏数据

## 创建你的 fork

本仓库是脱敏后的快照。要在保留上游历史的前提下发布为 GitHub fork：

1. 在 GitHub 上 fork [that-sky-project/that-sky-xysky-udp](https://github.com/that-sky-project/that-sky-xysky-udp)。
2. 克隆你的 fork：
   ```bash
   git clone https://github.com/YOUR_GITHUB_USERNAME/that-sky-xysky-udp.git
   cd that-sky-xysky-udp
   ```
3. 将本仓库的脱敏内容覆盖到克隆目录，但不要替换 `.git`：
   ```bash
   tar -C /path/to/skyline-server-opensource/repo --exclude=.git -cf - . | tar -xf -
   ```
4. 检查、提交并推送：
   ```bash
   git add .
   git commit -m "feat: open-source Skyline server stack"
   git push origin main
   ```

不要推送真实凭据、玩家数据、数据库、日志、备份、TLS 私钥、游戏资源或闭源账号服务二进制。

## 快速开始

```bash
git clone https://github.com/YOUR_GITHUB_USERNAME/skyline-server.git
cd skyline-server

# UDP 服务端
npm ci
cp config.example.yml config.yml
# 编辑 config.yml：public_uri、端口、QWD URL、指标。
npm test
npm start

# 管理后台
cd admin
python3 -m venv venv
. venv/bin/activate
pip install -r requirements.txt
cp settings.example.json settings.json
# 按 deploy/README.md 生成 PASSWORD_HASH 与 SECRET_KEY，再编辑 settings.json。
python -m gunicorn --bind 127.0.0.1:8443 --workers 1 --threads 4 app:create_app()

# MOTD 代理（另开终端）
cd ../motd-proxy
UPSTREAM_HOST=127.0.0.1 UPSTREAM_PORT=18080 LISTEN_PORT=8081 node proxy.js
```

生产部署请使用 `deploy/systemd/` 中的单元，并阅读 `deploy/README.md`。

## 配置

| 文件 | 用途 |
| --- | --- |
| `config.example.yml` | UDP 房间服务配置，复制为 `config.yml`。 |
| `debug.example.yml` | 数据包/通道调试开关，需要时复制为 `debug.yml`。 |
| `config/config.example.yml` | 账号服务配置，复制为 `config/config.yml`。 |
| `config/cache.example.yml` | 缓存/Redis 配置，复制为 `config/cache.yml`。 |
| `config/motd.example.json` | 登录 MOTD，复制到你的 MOTD 路径。 |
| `config/build_version.example.json` | 维护模式/构建版本，复制到你的数据路径。 |
| `admin/settings.example.json` | 管理员凭据与 Flask 密钥，复制为 `settings.json`。 |
| `admin/unlock_preset.example.json` | 最小解锁预设示例；请生成自己的完整预设。 |
| `.env.example` | 代理与部署使用的环境变量。 |

**不要提交真实凭据。** `settings.json`、`.env`、TLS 私钥、数据库、日志、备份和玩家数据都已被 `.gitignore` 排除。

### 生成密钥

```bash
python -c "from werkzeug.security import generate_password_hash; print(generate_password_hash('change-me'))"
python -c "import secrets; print(secrets.token_hex(32))"
```

## 数据与隐私

- 仓库**不包含** `sky.db`、玩家数据、聊天归档、日志、备份、TLS 私钥或下载的游戏资源。
- 管理后台的聊天归档只保存审核所需字段，最多保留 30 天。
- 会话令牌只用于校验，不写入归档或审计日志。
- 不要在公开 issue 中粘贴生产日志、玩家标识或凭据。

## 安全

报告漏洞前请阅读 [SECURITY.md](SECURITY.md)。不要在公开 issue 中披露密钥、玩家数据或利用细节。

## 贡献

请阅读 [CONTRIBUTING.md](CONTRIBUTING.md)。参与即表示同意 [Code of Conduct](CODE_OF_CONDUCT.md)。

## 许可证

本项目使用 **GNU Affero General Public License v3.0 (AGPL-3.0)**，见 [LICENSE](LICENSE) 与 [NOTICE](NOTICE)。

由于本仓库 fork 自 AGPL-3.0 项目，如果你将修改后的版本作为网络服务运行，必须向该服务的用户提供对应源代码。

## 致谢

- 上游：[that-sky-project/that-sky-xysky-udp](https://github.com/that-sky-project/that-sky-xysky-udp)
- That Sky Project 社区
- 所有开源 Sky 服务端生态贡献者
