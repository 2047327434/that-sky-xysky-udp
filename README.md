# Skyline Server

中文 · [English](README.en.md)

> **免责声明**
>
> 本项目为面向 **Sky: Children of the Light** 私服的开源服务端栈，与 thatgamecompany 无关联、未获其背书或赞助。Sky: Children of the Light 是 thatgamecompany 的商标。
>
> 请仅在你拥有合法授权的场景使用本项目。本仓库不包含游戏资源、玩家数据、凭据、TLS 私钥或闭源二进制。运营者需自行确保部署、数据留存与内容审核符合所在地法律法规及游戏服务条款。
>
> 本项目使用 **AGPL-3.0** 许可。将修改后的版本作为网络服务运行时，必须向该服务的用户提供对应源代码。

---

## 目录

- [项目概述](#项目概述)
- [设计原则](#设计原则)
- [架构](#架构)
- [管理后台](#管理后台)
- [仓库结构](#仓库结构)
- [环境要求](#环境要求)
- [部署方式](#部署方式)
  - [方式 A：systemd 部署（推荐）](#方式-asystemd-部署推荐)
  - [方式 B：手动部署](#方式-b手动部署)
- [配置参考](#配置参考)
- [运维](#运维)
- [安全](#安全)
- [可观测性](#可观测性)
- [故障排查](#故障排查)
- [创建你的 fork](#创建你的-fork)
- [贡献](#贡献)
- [许可证](#许可证)
- [致谢](#致谢)

---

## 项目概述

Skyline Server 是面向 **Sky: Children of the Light** 私服的模块化、自托管服务端栈。本仓库 fork 自 [that-sky-project/that-sky-xysky-udp](https://github.com/that-sky-project/that-sky-xysky-udp)，并在开源 UDP 房间服务端的基础上，集成管理后台、HTTP/MOTD 代理、可选插件、部署单元与运维文档。

项目面向需要可维护、可审计、可复现部署的服务端运营者。实时网络、账号 HTTP/WebSocket、内容审核与运营管理被拆分为独立服务，便于分别部署、监控与升级。

### 项目概况

| 项目 | 说明 |
| --- | --- |
| 项目定位 | 模块化 Sky 私服服务端栈 |
| 上游项目 | [that-sky-project/that-sky-xysky-udp](https://github.com/that-sky-project/that-sky-xysky-udp) |
| 核心运行时 | Node.js 20+、Python 3.10+、SQLite 3 |
| 部署方式 | systemd（生产推荐）或手动部署 |
| 管理能力 | 玩家、举报、聊天归档、奖励、季节、MOTD、监控与趋势 |
| 许可证 | AGPL-3.0 |

### 文档导航

| 文档 | 内容 |
| --- | --- |
| [README.md](README.md) | 项目介绍、部署与运维总览 |
| [README.en.md](README.en.md) | English documentation |
| [deploy/README.md](deploy/README.md) | systemd 部署与生产环境说明 |
| [docs/architecture.md](docs/architecture.md) | 架构、组件职责与信任边界 |
| [SECURITY.md](SECURITY.md) | 漏洞报告与安全策略 |
| [CONTRIBUTING.md](CONTRIBUTING.md) | 贡献流程与代码规范 |
| [LICENSE](LICENSE) / [NOTICE](NOTICE) | 许可证与上游归属说明 |

---

## 设计原则

- **职责分离。** 实时 UDP、账号 HTTP/WebSocket、内容审核与运营管理相互隔离。
- **最小权限。** systemd 单元使用 `ProtectSystem=strict`、`ProtectHome=true`，仅放行必要写路径。
- **数据最小化。** 仓库不包含数据库、玩家数据、聊天归档、日志、备份、TLS 私钥或下载的游戏资源。
- **运营安全。** 示例配置使用占位符；生产密钥在部署时注入，绝不提交到仓库。
- **上游兼容。** UDP 服务端保持对上游 XYSky 项目的 fork 关系，并遵守 AGPL-3.0 许可义务。

---

## 架构

![服务端架构](docs/server-architecture.svg)

| 组件 | 职责 |
| --- | --- |
| `src/` | ENet/UDP 实时房间服务：加入、关卡、移动、权威选举、QWD 集成、游戏消息中继。 |
| `admin/` | Flask/Gunicorn 管理后台：玩家、审核、举报、聊天归档、邮件、魔法道具、季节、MOTD、烛火倍率、监控与趋势。 |
| `motd-proxy/` | HTTP/WebSocket 反向代理：MOTD 替换、在线好友增强、好友加入处理、账号聊天转发与归档。 |
| `plugins/` | 可选账号服务插件：聊天过滤、垃圾消息评分、连接日志、烛火倍率。 |
| `config/` | 账号服务与缓存示例配置。 |
| `deploy/` | systemd 单元、drop-in 与部署说明。 |
| `docs/` | 架构与运维文档。 |

### 请求流程

1. 游戏客户端连接 UDP 房间服务端，进行实时游戏通信。
2. 账号、社交与聊天请求经 HTTP/WebSocket 代理转发至账号服务。
3. 成功的账号聊天消息由代理归档，用于内容审核，最多保留 30 天。
4. 管理后台读取共享 SQLite 数据库，并在审核与运营操作中执行受控写入。
5. 趋势定时器采样聚合指标，并执行审计与聊天归档的保留策略。

> 账号服务 `sky-xysky` 是独立的闭源二进制，**不包含**在本仓库中。运营者需要自行提供兼容的二进制与游戏数据。

---

## 管理后台

管理后台基于 Flask/Gunicorn，提供登录保护、CSRF 防护、受控写入与审计时间线。普通读取使用只读 SQLite 连接，写操作通过短事务执行。

### 功能矩阵

| 模块 | 能力 |
| --- | --- |
| 概览 | 用户总数、在线标记、数据库大小、最近登录、服务状态与维护模式。 |
| 用户管理 | 搜索、分页、在线状态、客户端版本、地图、登录时间、货币摘要。 |
| 玩家资料 | 货币、装扮、身高/体型、光翼、好友、设备、会话、封禁记录、进度统计、一键解锁、逐项进度编辑。 |
| 举报与处罚 | 状态/类型/被举报人筛选、举报详情、被举报玩家近期聊天上下文、标记处理/驳回/登录限制。 |
| 玩家消息 | 保留期内总量、时间范围统计、按发送者筛选、时间线分页、消息 ID/频道/关卡。 |
| 社交审核 | 社交动态筛选、作者/关键词搜索、举报/隐藏/点赞统计、隐藏/恢复。 |
| 邮件与广播 | 单发/群发、有效期、预览签名、审计记录。 |
| 魔法发放 | 道具目录、数量、单发/群发、通知邮件。 |
| 季节与活动 | 活动文件选择、时间窗编辑、差异预览、保存后重启账号服务。 |
| 物品与解锁 | 物品目录搜索、发放装扮、新玩家白鸟套初始化、解锁预设管理。 |
| MOTD/维护/烛火 | 登录公告、维护模式、烛火倍率。 |
| 监控与趋势 | 服务状态、端口、资源、日志、5 分钟聚合趋势。 |
| 审计 | 按玩家、操作类型、时间线查看管理员变更记录。 |

### 后台预览

> 以下截图使用脱敏模拟数据生成，仅用于展示界面与功能，不包含生产玩家数据。

<p align="center">
  <img src="docs/screenshots/dashboard.jpg" width="32%" alt="后台概览">
  <img src="docs/screenshots/users.jpg" width="32%" alt="用户管理">
  <img src="docs/screenshots/reports.jpg" width="32%" alt="举报与处罚">
</p>
<p align="center">
  <img src="docs/screenshots/chat-messages.jpg" width="32%" alt="玩家消息">
  <img src="docs/screenshots/social.jpg" width="32%" alt="社交审核">
  <img src="docs/screenshots/items.jpg" width="32%" alt="物品管理">
</p>

### 权限与数据边界

- 管理后台需要登录，所有 POST 请求校验 CSRF。
- 普通读取使用只读 SQLite 连接；写操作通过短事务执行，并写入审计事件。
- 聊天归档最多保留 30 天；会话令牌不写入归档或审计日志。
- 生产部署应将后台限制在可信网络，并通过 HTTPS 访问。

---

## 仓库结构

```text
.
├── src/                     # UDP 房间服务端（XYSky UDP fork）
├── scripts/                 # 构建、打包与冒烟测试脚本
├── admin/                   # Flask/Gunicorn 管理后台
├── motd-proxy/              # HTTP/WebSocket 代理与聊天归档脚本
├── plugins/                 # 可选账号服务插件
├── config/                  # 账号服务与缓存示例
├── deploy/                  # systemd 单元与部署指南
├── docs/                    # 架构图与文档
├── config.example.yml       # UDP 服务端示例配置
├── debug.example.yml        # 数据包/通道调试开关
├── package.json             # Node.js 依赖与脚本
└── README.md
```

---

## 环境要求

| 组件 | 要求 |
| --- | --- |
| 操作系统 | 带 systemd 的 Linux（生产环境推荐） |
| Node.js | >= 20；推荐 Node.js 22 LTS |
| Python | >= 3.10；管理后台推荐 Python 3.12 |
| 数据库 | SQLite 3 |
| 反向代理 | 可选，用于 TLS 终止与域名路由 |
| 游戏数据 | 你自己的兼容客户端数据与账号服务二进制 |

---

## 部署方式

支持两种部署路径：

- **systemd 部署（生产推荐）。** 使用仓库提供的单元、drop-in 与显式写路径。
- **手动部署（开发与小规模安装）。** 在终端或进程管理器中分别运行各服务。

本仓库不发布容器镜像。如需容器化，请自行构建并固定镜像版本，同时保持下述文件系统与密钥边界。

### 方式 A：systemd 部署（推荐）

#### 1. 准备主机

尽可能创建独立服务账号，并准备目录结构：

```bash
sudo useradd --system --home /opt/xysky --shell /usr/sbin/nologin skyline || true
sudo mkdir -p /opt/xysky /opt/xysky-admin /opt/xysky/data/db
sudo mkdir -p /opt/xysky/data/events /opt/xysky/data/server /var/lib/xysky-motd
sudo chown -R skyline:skyline /opt/xysky /opt/xysky-admin /var/lib/xysky-motd
```

示例单元为兼容现有部署使用 `root`。生产环境建议使用独立用户，并相应调整 `User=`、`Group=` 与文件所有权。

#### 2. 安装运行时

从发行版或可信运行时管理器安装 Node.js 20+ 与 Python 3.10+，并验证：

```bash
node --version
npm --version
python3 --version
```

#### 3. 部署源码

```bash
sudo -u skyline git clone https://github.com/YOUR_GITHUB_USERNAME/skyline-server.git /opt/xysky
cd /opt/xysky

npm ci
```

管理后台：

```bash
cd /opt/xysky-admin
sudo -u skyline python3 -m venv venv
sudo -u skyline ./venv/bin/pip install -r /opt/xysky/admin/requirements.txt
```

#### 4. 配置 UDP 服务端

```bash
cd /opt/xysky
sudo -u skyline cp config.example.yml config.yml
sudo -u skyline cp debug.example.yml debug.yml   # 可选
```

至少配置以下项目：

- `room.host` 与 `room.port`
- `room.public_uri`（客户端可访问的地址）
- 使用房间权威时配置 `qwd.url`；独立模式留空
- 需要 Prometheus 抓取时配置 `metrics.enabled`、`metrics.host` 与 `metrics.port`

验证配置：

```bash
npm test
```

#### 5. 配置账号服务

账号服务为闭源二进制，不包含在仓库中。请将兼容二进制放到 `deploy/systemd/sky-xysky.service` 引用的路径，或调整 `ExecStart`。

```bash
cd /opt/xysky
sudo -u skyline cp config/config.example.yml config/config.yml
sudo -u skyline cp config/cache.example.yml config/cache.yml
```

在 `config/config.yml` 与 `config/cache.yml` 中设置数据库路径、JWT 密钥、数据库凭据、Redis 密码、CDN Key、MQTT 密码与审核 Token。密钥生成命令见[生成密钥](#生成密钥)。

#### 6. 配置管理后台

```bash
cd /opt/xysky-admin
sudo -u skyline cp settings.example.json settings.json
sudo -u skyline chmod 600 settings.json
```

生成密码哈希与 Flask 密钥：

```bash
python3 -c "from werkzeug.security import generate_password_hash; print(generate_password_hash('change-me'))"
python3 -c "import secrets; print(secrets.token_hex(32))"
```

写入 `settings.json`：

```json
{
  "ADMIN_USER": "admin",
  "PASSWORD_HASH": "REPLACE_WITH_WERKZEUG_PASSWORD_HASH",
  "SECRET_KEY": "REPLACE_WITH_RANDOM_SECRET"
}
```

为管理后台提供 TLS 证书，路径与 `deploy/systemd/xysky-admin.service` 保持一致；或在反向代理终止 TLS，并将 Gunicorn 绑定到回环地址。

#### 7. 配置 MOTD 代理

代理通过环境变量读取上游与监听配置。示例单元使用：

```ini
Environment=UPSTREAM_HOST=127.0.0.1
Environment=UPSTREAM_PORT=18080
Environment=LISTEN_HOST=0.0.0.0
Environment=LISTEN_PORT=80
```

按需设置 `MOTD_FILE`、`ONLINE_FRIENDS_SCRIPT`、`CHAT_ARCHIVE_SCRIPT`、`DOWNLOAD_FILE` 与 `WS_FIX_DOWNLOAD_FILE`。聊天归档脚本需要对数据库目录的写权限；示例 drop-in 仅放行 `/opt/xysky/data/db`。

#### 8. 安装 systemd 单元

```bash
sudo cp deploy/systemd/*.service /etc/systemd/system/
sudo cp deploy/systemd/*.timer /etc/systemd/system/
sudo mkdir -p /etc/systemd/system/xysky-admin.service.d
sudo cp deploy/systemd/xysky-admin.service.d/*.conf /etc/systemd/system/xysky-admin.service.d/
sudo mkdir -p /etc/systemd/system/xysky-motd-proxy.service.d
sudo cp deploy/systemd/xysky-motd-proxy.service.d/*.conf /etc/systemd/system/xysky-motd-proxy.service.d/
sudo systemctl daemon-reload
```

#### 9. 按顺序启动服务

```bash
sudo systemctl enable --now sky-xysky.service
sudo systemctl enable --now sky-xysky-udp.service
sudo systemctl enable --now xysky-motd-proxy.service
sudo systemctl enable --now xysky-admin.service
sudo systemctl enable --now xysky-admin-trends.timer
```

验证：

```bash
systemctl is-active sky-xysky sky-xysky-udp xysky-motd-proxy xysky-admin xysky-admin-trends.timer
systemctl status xysky-motd-proxy --no-pager
journalctl -u xysky-motd-proxy -n 100 --no-pager
```

#### 10. TLS 与反向代理

在可信反向代理或负载均衡器终止 TLS。建议控制项：

- 管理后台：仅 HTTPS，限制在可信网络或 VPN。
- HTTP/WebSocket 代理：TLS 终止、请求大小限制与速率限制。
- UDP 服务端：仅暴露 ENet 端口，不要公开数据库或管理端口。
- 在边缘设置安全 Cookie、HSTS 与严格 Content Security Policy。

#### 11. 防火墙

仅放行部署所需端口。典型示例：

| 端口 | 协议 | 用途 |
| --- | --- | --- |
| 80 | TCP | HTTP 代理 / 重定向 |
| 443 | TCP | TLS 终止 |
| 8443 | TCP | 管理后台（限制可信网络） |
| 19132 | UDP | UDP 房间服务端（示例） |
| 25565 | TCP | 旧版 HTTP/WebSocket 代理（如使用） |
| 9100 | TCP | Prometheus 指标（仅回环或可信网络） |

### 方式 B：手动部署

适用于开发或小规模安装。

```bash
git clone https://github.com/YOUR_GITHUB_USERNAME/skyline-server.git
cd skyline-server

# UDP 服务端
npm ci
cp config.example.yml config.yml
npm test
npm start

# 管理后台
cd admin
python3 -m venv venv
. venv/bin/activate
pip install -r requirements.txt
cp settings.example.json settings.json
# 生成 PASSWORD_HASH 与 SECRET_KEY，再编辑 settings.json。
python -m gunicorn --bind 127.0.0.1:8443 --workers 1 --threads 4 app:create_app()

# MOTD 代理（另开终端）
cd ../motd-proxy
UPSTREAM_HOST=127.0.0.1 UPSTREAM_PORT=18080 LISTEN_PORT=8081 node proxy.js
```

---

## 配置参考

| 文件 | 用途 |
| --- | --- |
| `config.example.yml` | UDP 房间服务配置，复制为 `config.yml`。 |
| `debug.example.yml` | 数据包与通道调试开关，需要时复制为 `debug.yml`。 |
| `config/config.example.yml` | 账号服务配置，复制为 `config/config.yml`。 |
| `config/cache.example.yml` | 缓存与 Redis 配置，复制为 `config/cache.yml`。 |
| `config/motd.example.json` | 登录 MOTD，复制到 MOTD 路径。 |
| `config/build_version.example.json` | 维护模式与构建版本，复制到数据路径。 |
| `admin/settings.example.json` | 管理员凭据与 Flask 密钥，复制为 `settings.json`。 |
| `admin/unlock_preset.example.json` | 最小解锁预设示例；请生成自己的完整预设。 |
| `.env.example` | 代理与部署使用的环境变量。 |

### 生成密钥

```bash
python3 -c "from werkzeug.security import generate_password_hash; print(generate_password_hash('change-me'))"
python3 -c "import secrets; print(secrets.token_hex(32))"
```

### 数据库初始化

管理后台启动时会创建辅助表，包括：

- `player_chat_archive`：审核相关账号聊天
- `admin_audit_events`：管理审计历史
- `admin_metric_samples`：聚合趋势采样

其余 schema 由账号服务负责。确保需要写入的服务对数据库目录有权限，并在升级前备份数据库。

### 保留策略

| 数据 | 保留期 |
| --- | --- |
| 聊天归档 | 最多 30 天 |
| 管理审计事件 | 30 天 |
| 指标采样 | 90 天 |

---

## 运维

### 服务管理

```bash
systemctl status xysky-motd-proxy --no-pager
systemctl restart xysky-motd-proxy
journalctl -u xysky-motd-proxy -f
```

### 健康检查

- 所有单元 `systemctl is-active` 为 active。
- 代理日志应显示监听成功，且没有持续的上游失败。
- 管理后台通过 HTTPS 返回 HTTP 200。
- UDP 服务端日志应显示 ENet 端点已绑定。
- 聊天归档仅应因成功的账号聊天请求而增长。

### 备份

```bash
sudo systemctl stop xysky-motd-proxy xysky-admin
sudo sqlite3 /opt/xysky/data/db/sky.db ".backup '/var/backups/sky-$(date +%F).db'"
sudo systemctl start xysky-admin xysky-motd-proxy
```

同时备份配置文件、TLS 材料与数据库。备份应存放在仓库之外，并限制访问权限。

### 升级

```bash
cd /opt/xysky
sudo -u skyline git pull --ff-only
sudo -u skyline npm ci
cd /opt/xysky-admin
sudo -u skyline ./venv/bin/pip install -r /opt/xysky/admin/requirements.txt
sudo systemctl restart sky-xysky-udp xysky-motd-proxy xysky-admin
sudo systemctl restart xysky-admin-trends.timer
```

重启生产服务前先运行测试套件。

### 回滚

1. 停止受影响的服务。
2. 恢复上一版本源码与配置。
3. 如果执行过 schema 迁移，恢复数据库备份。
4. 单元有变化时执行 `systemctl daemon-reload`。
5. 重启服务并执行健康检查。

---

## 安全

- 不要提交 `settings.json`、`.env`、TLS 私钥、数据库、日志、备份或玩家数据。
- 以最小权限运行服务，并保持 `ProtectSystem=strict`。
- 将管理后台限制在可信网络，并强制 HTTPS。
- 任何疑似泄露后立即轮换密钥。
- 将修改后的版本作为公开网络服务运行前，请确认 AGPL-3.0 义务。
- 按 [SECURITY.md](SECURITY.md) 私下报告漏洞。

---

## 可观测性

- 在 `config.yml` 中启用可选 Prometheus 端点，并从可信网络抓取。
- 使用结构化日志与集中式日志保留。
- 监控服务重启、上游失败、数据库大小、聊天归档增长与管理审计事件。
- 趋势定时器每 5 分钟写入一次聚合采样。

---

## 故障排查

| 现象 | 可能原因 | 处理方式 |
| --- | --- | --- |
| `attempt to write a readonly database` | systemd 沙箱未放行数据库路径 | 在对应 drop-in 的 `ReadWritePaths` 中加入数据库目录。 |
| `EADDRINUSE` | 端口冲突 | 修改配置端口或停止冲突服务。 |
| 管理后台返回 503 | 数据库路径、权限或 schema 问题 | 检查 `journalctl -u xysky-admin`、数据库所有权与迁移。 |
| 代理返回 502 | 账号服务未启动或不可达 | 检查 `sky-xysky.service` 与 `UPSTREAM_HOST`/`UPSTREAM_PORT`。 |
| 聊天归档为空 | 请求未到达 `/account/chat/send`，或数据库写入失败 | 检查代理日志、上游状态与数据库权限。 |
| Node.js 语法或运行时错误 | Node.js 版本不受支持 | 使用 Node.js 20+，推荐 Node.js 22 LTS。 |

---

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

---

## 贡献

请阅读 [CONTRIBUTING.md](CONTRIBUTING.md)。参与即表示同意 [Code of Conduct](CODE_OF_CONDUCT.md)。

---

## 许可证

本项目使用 **GNU Affero General Public License v3.0 (AGPL-3.0)**，见 [LICENSE](LICENSE) 与 [NOTICE](NOTICE)。

由于本仓库 fork 自 AGPL-3.0 项目，如果你将修改后的版本作为网络服务运行，必须向该服务的用户提供对应源代码。

---

## 致谢

- 上游：[that-sky-project/that-sky-xysky-udp](https://github.com/that-sky-project/that-sky-xysky-udp)
- That Sky Project 社区
- 所有开源 Sky 服务端生态贡献者
