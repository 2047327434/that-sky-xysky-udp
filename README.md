# SkyLine Admin Console

面向 XYSky 兼容服务端的独立运营后台与官方 API 桥接层。

管理后台不直接暴露 XYSky 账号服务，而是通过本机 `admin-bridge` 插件调用官方 Repository、staticData、dailyQuest、eventEngine 与 WebSocket API，所有敏感写入都有审计记录。

- 当前版本：`2.10.1`
- 技术栈：Python 3.12、Flask 3、Gunicorn、SQLite
- 桥接插件：`admin-bridge` v2.1.0（XYSky 插件 API 1.1.x，Node.js 22）
- 许可：AGPL-3.0
- 上游项目：[that-sky-project/that-sky-xysky-udp](https://github.com/that-sky-project/that-sky-xysky-udp)

> **免责声明**
>
> 本项目是独立的私服运营工具，与 thatgamecompany 无关联、未获其背书或赞助。Sky: Children of the Light 是 thatgamecompany 的商标。
>
> 请仅在拥有合法授权的环境中部署和使用。运营者需自行确保服务部署、数据处理、内容审核和玩家管理符合所在地法律法规及游戏服务条款。
>
> 本项目使用 AGPL-3.0。将修改后的版本作为网络服务运行时，需要向该服务的用户提供对应源代码。

---

## 功能

### 玩家与资源

- 玩家搜索、资料、在线状态、好友关系
- 货币、物品、Buff、消耗品、光翼、收集品与进度编辑
- 外观、身高体型、存档写入（走官方 Repository）

### 任务与活动

- 每日任务阵容与完成率看板，一键重新生成
- 任务进度查询，按玩家重置或清理
- 季节排期：结构化编辑 `season.yaml`，保存后热重载并校验，失败回滚
- 活动日程与预览，按北京时间查看生效、即将开始与已结束
- 季节返场投票：玩家按游戏 ID 每日一票，后台按日统计并可一键排到次日 24 小时

### 社交与审核

- 内容审核：社交动态隐藏与恢复，支持批量
- 举报处理：举报队列、聊天上下文、近 7 天异常行为摘要、登录限制
- 聊天归档：关键词搜索，保留 30 天
- 消息审核：违禁词命中队列，领取、处理、封禁
- 行为审核：玩家近 7 天可观测异常行为，自动分级进入队列
- 违规 / 处罚：处罚统计、封禁名单、警告与解除

### 消息与运维

- 单人消息、全服邮件、消息投递状态、MOTD
- WebSocket 单人通知与全服广播
- 服务监控、趋势报表、节点管理
- 插件状态与官方操作面板
- 子账号管理：按模块分配权限，服务端逐请求强制校验

### 行为审核

`plugins/behavior-watch.js` 记录玩家近 7 天可观测信号，写入独立库 `behavior_watch.db`：

```text
聊天刷屏 / 重复内容      onPlayerChat
社交骚扰                 /account/set_friends、set_friend_statues
消息轰炸                 /account/send_message
连接抖动                 onPlayerConnect（仅记录，不进队列）
人工标记                 后台「行为审核 → 人工标记」
```

风险分累计后分级：≥50 P0、≥25 P1、≥12 P2，进入待审核队列；被举报每次额外计 12 分。

> 服务端看不到移动、飞行、加速等客户端行为，行为库记录的是协议层可观测信号与人工标记，不等同于作弊结论。

## 仓库结构

```text
app.py                  Flask 管理后台
official_client.py      桥接客户端
season_editor.py        季节排期编辑器
trend_sampler.py        趋势采样
plugins/                账号服务插件（12 个）
templates/              页面模板
static/                 样式与脚本
config/                 配置示例
data/                   运行时数据模板（仅示例）
deploy/                 systemd 与 Nginx 模板
docker/                 Docker 部署文件
docs/                   文档
scripts/                初始化与维护脚本
tools/                  离线工具
```

## 环境条件

```text
Python 3.12
Flask 3.1、Gunicorn 27
SQLite 3
Node.js 22（账号服务插件运行时）
XYSky 账号服务插件 API 1.1.x
```

## 快速开始

本地开发：

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
python3 scripts/bootstrap_settings.py --output settings.json
.venv/bin/flask --app app run --debug
```

生产部署（详细步骤见 [docs/deployment-zh.md](docs/deployment-zh.md)）：

```bash
sudo scripts/init_data_dir.py --root /opt/xysky/data --admin-state /opt/xysky-admin
sudo install -m 640 plugins/admin-bridge.js /opt/xysky/plugins/admin-bridge.js
sudo install -m 644 deploy/*.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now sky-xysky xysky-admin
```

> 安装依赖请用 `venv/bin/python -m pip`，不要直接调用 `venv/bin/pip`（shebang 可能指向旧路径）。

Docker 部署见 [docs/docker-zh.md](docs/docker-zh.md)。

## 运行时数据目录

管理后台与插件读写 `/opt/xysky/data`，仓库只提供模板：

```bash
sudo scripts/init_data_dir.py --root /opt/xysky/data --admin-state /opt/xysky-admin
```

脚本只创建缺失文件，首次生成桥接密钥，支持 `--dry-run`。文件清单、禁止提交项与插件对应关系见 [docs/data-zh.md](docs/data-zh.md)。

## 插件

所有插件位于 [plugins/](plugins/)，安装脚本会备份后复制到 `/opt/xysky/plugins` 并重启账号服务：

```bash
sudo ./plugins/install.sh
```

| 插件 | 版本 | 作用 |
| --- | --- | --- |
| `admin-bridge.js` | 2.1.0 | 官方 API 桥接层；聊天归档与审核命中，行为库读写动作 |
| `account-link.js` | 1.0.0 | 游戏内华为账号绑定（官方未实现的 `/account/link_external`） |
| `behavior-watch.js` | 1.0.0 | 玩家行为监测，独立库 `behavior_watch.db` |
| `chat-commands.js` | 1.8.6 | `/指令` 聊天命令集 |
| `chat-filter.js` | 1.0.0 | 聊天过滤 |
| `spam-scorer.js` | 1.0.0 | 垃圾消息评分 |
| `spam-blocker.js` | 1.0.0 | 垃圾消息拦截 |
| `connection-logger.js` | 1.0.0 | 连接日志 |
| `new-player-emotes.js` | 1.0.2 | 新手礼包动作菜单等级修复 |
| `collectible-level-12.js` | 1.0.0 | 一次性维护：收集品等级修正 |
| `wax-yield.js` | 4.0.0 | 烛火倍率结算 |
| `motd-manager.js` | 1.0.0 | MOTD 文件管理 |

用途、依赖与安全边界见 [plugins/README.md](plugins/README.md)。

## 后台页面

```text
总览            实时状态、在线人数、趋势
玩家中心        玩家搜索、资料、身高体型、在线状态、货币、物品、Buff
任务与活动      每日任务、任务进度、季节排期、活动日程、活动预览、静态数据
社交与审核      内容审核、举报处理、聊天归档、消息审核、行为审核、违规/处罚、好友关系
消息中心        单人消息、全服邮件、消息状态、MOTD
实时通知        单人 WebSocket、全服广播
官方插件        插件状态与官方操作
服务监控        systemd 服务、资源占用、日志
节点管理        QWD 节点与玩家
趋势报表        玩家与货币趋势
```

## 桥接层

请求格式：

```http
POST http://127.0.0.1:18080/plugin/admin-bridge/<action>
Content-Type: application/json
X-Admin-Bridge-Secret: <shared secret>
X-Admin-Actor: <operator>
```

```bash
curl -sS -H "X-Admin-Bridge-Secret: $ADMIN_BRIDGE_SECRET" \
  -X POST http://127.0.0.1:18080/plugin/admin-bridge/health
```

动作清单见 [docs/api.md](docs/api.md)，安装与扩展方式见 [docs/bridge.md](docs/bridge.md)。

写入动作会记录审计；批量操作单次最多 50 个玩家；静态文件写入需携带 revision 指纹。

## 安全模型

- 管理后台仅通过本机回环 `127.0.0.1:18080` 调用桥接，不暴露公网
- 浏览器侧只有 HTTPS 入口、登录会话、CSRF 与 CSP
- 数据库只读连接用于查询，业务写入优先走官方 API
- 仓库不包含玩家数据、数据库、日志、TLS 私钥与生产凭据
- 桥接密钥文件权限 640，属主 root、属组账号服务运行组

## 运维

```bash
systemctl status sky-xysky xysky-admin
journalctl -u sky-xysky -n 100 --no-pager
journalctl -u xysky-admin -n 100 --no-pager
```

- 数据库维护：`scripts/db_maintenance.py`
- 备份与恢复：`deploy/xysky-db-backup.service`
- 升级：替换插件与后台文件 → `systemctl restart sky-xysky xysky-admin` → `health` 校验
- 回滚：恢复上一版插件与后台文件后重启；季节配置有备份文件可回退

## 故障排查

| 现象 | 检查 |
| --- | --- |
| 页面提示官方接口不可用 | `sky-xysky` 是否运行、插件是否加载、桥接端口 18080 |
| 桥接 401 | 密钥文件是否存在、后台与插件是否读同一路径 |
| 桥接 404 unknown action | 插件版本是否包含该动作，是否重启过账号服务 |
| 季节保存后不生效 | 事件引擎是否 reload、`season.yaml` 是否被覆盖 |
| 登录后立刻掉线 | 主库是否被外部工具并发写入、WAL 是否有残留 |

## 文档

| 文档 | 内容 |
| --- | --- |
| [docs/deployment-zh.md](docs/deployment-zh.md) | 生产部署、systemd、Nginx、HTTPS |
| [docs/data-zh.md](docs/data-zh.md) | 运行时数据目录与初始化 |
| [docs/docker-zh.md](docs/docker-zh.md) | Docker 部署 |
| [docs/bridge.md](docs/bridge.md) | 桥接安装、认证与扩展 |
| [docs/api.md](docs/api.md) | 桥接动作参考 |
| [docs/architecture.md](docs/architecture.md) | 组件与信任边界 |
| [docs/huawei-login-zh.md](docs/huawei-login-zh.md) | 华为登录与绑定 |
| [docs/new-player-bundle-zh.md](docs/new-player-bundle-zh.md) | 新手大礼包实现方式 |
| [docs/android-client-zh.md](docs/android-client-zh.md) | Android 客户端接入自部署服务器 |
| [docs/season-vote-zh.md](docs/season-vote-zh.md) | 季节返场投票与一键排期 |
| [docs/admin-accounts-zh.md](docs/admin-accounts-zh.md) | 子账号与模块权限 |

近期发布：

- [2.10.1 运行时数据模板](docs/release-2.10.1-zh.md)
- [2.10.0 行为审核](docs/release-2.10.0-zh.md)
- [2.8.0 华为绑定与任务活动](docs/release-2.8.0-zh.md)

## 贡献

提交前请确认：

```text
python3 -m py_compile app.py
node --check plugins/<changed>.js
```

不要提交密钥、玩家数据、数据库、日志或生产配置。详见 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 许可证

AGPL-3.0，见 [LICENSE](LICENSE)。
