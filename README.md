# SkyLine Admin Console

面向 XYSky 兼容服务端的独立运营后台与官方 API 桥接层。

Skyline Admin Console 将玩家运营、活动排期、社交审核、消息通知、服务监控和官方插件能力整合到一个可审计的 Web 界面中。管理后台不直接暴露 XYSky 账号服务，而是通过本机 `admin-bridge` 插件调用官方 Repository、staticData、dailyQuest、eventEngine 和 WebSocket API。

- 当前版本：`2.5.0`
- 管理后台：Flask 3 + Gunicorn
- 桥接插件：`admin-bridge` v2.0.0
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

## 目录

- [项目定位](#项目定位)
- [功能概览](#功能概览)
- [新手大礼包实现方式](#新手大礼包实现方式)
- [插件目录](#插件目录)
- [部署流程](docs/deployment-zh.md)
- [Docker 部署](docs/docker-zh.md)
- [华为账号登录与绑定](docs/huawei-login-zh.md)
- [启动器账号登录](docs/launcher-zh.md)
- [启动器 App（Android）](launcher/README.md)
- [Canvas 登录壳构建](docs/canvas-launcher-zh.md)
- [客户端安装包接入（Android）](#客户端安装包接入android)
- [系统架构](#系统架构)
- [仓库结构](#仓库结构)
- [环境条件](#环境条件)
- [本地开发](#本地开发)
- [生产部署](#生产部署)
  - [1. 创建运行用户与目录](#1-创建运行用户与目录)
  - [2. 安装管理后台](#2-安装管理后台)
  - [3. 配置管理员认证](#3-配置管理员认证)
  - [4. 配置桥接密钥](#4-配置桥接密钥)
  - [5. 安装 admin-bridge 插件](#5-安装-admin-bridge-插件)
  - [6. 配置环境变量](#6-配置环境变量)
  - [7. 启动 systemd 服务](#7-启动-systemd-服务)
  - [8. 配置 HTTPS 反向代理](#8-配置-https-反向代理)
  - [9. 验证部署](#9-验证部署)
- [配置参考](#配置参考)
- [桥接层使用](#桥接层使用)
- [Admin Bridge API](#admin-bridge-api)
- [2.9.0 发布说明](docs/release-2.9.0-zh.md)
- [2.8.0 发布说明](docs/release-2.8.0-zh.md)
- [2.5.0 发布说明](docs/release-2.5.0-zh.md)
- [2.4.0 发布说明](docs/release-2.4.0-zh.md)
- [2.3.0 发布说明](docs/release-2.3.0-zh.md)
- [2.1.1 发布说明](docs/release-2.1.1-zh.md)
- [2.1.0 发布说明](docs/release-2.1.0-zh.md)
- [安全模型](#安全模型)
- [运维手册](#运维手册)
- [故障排查](#故障排查)
- [升级与回滚](#升级与回滚)
- [上游项目与致谢](#上游项目与致谢)
- [贡献](#贡献)
- [许可证](#许可证)

---

## 项目定位

XYSky 账号服务提供玩家数据、任务、活动、聊天、消息和 WebSocket 等核心能力，但其官方接口面向游戏客户端，不适合直接作为运营后台使用。Skyline Admin Console 在这些能力之上提供面向运营人员的界面和受控调用层：

- **运营界面**：玩家检索、资料、身高体型、货币、物品、Buff、任务、季节、社交、举报、消息和监控。
- **官方能力优先**：玩家数据、货币、任务、消息、社交与活动写入通过 `admin-bridge` 调用官方 API。
- **独立部署**：管理后台与账号服务分离，通过本机回环地址和共享密钥通信。
- **可审计**：敏感写入动作记录操作者和目标；静态文件写入带 revision 指纹校验。
- **可回退**：季节配置先预览、再备份、原子写入；热重载失败时回退重启账号服务。
- **数据最小化**：仓库不包含玩家数据、数据库、日志、TLS 私钥、游戏资源或生产凭据。

### 适用场景

- 自托管 XYSky 兼容服务端的日常运营
- 私服管理后台的二次开发与品牌定制
- 预发布环境的功能验证和运营演练
- 需要将官方插件能力封装为受控 HTTP 动作的内部系统

### 不在范围内

- 不包含 XYSky 账号服务二进制
- 不包含游戏客户端、游戏资源或数据库内容
- 不提供游戏协议逆向、破解或绕过授权的能力
- 不替代账号服务自身的认证、封禁和协议校验

---

## 功能概览

### 总览与实时状态

- 用户总数、有效在线（官方 WebSocket）、QWD 房间、官方桥接状态
- CPU、内存、Swap、磁盘、网络和运行时长
- 最近玩家、快速入口和服务状态
- 10 秒轮询，失败时保留上次值并显示连接异常

### 玩家中心

- 玩家搜索、资料、在线状态
- 身高/体型档位编辑，保留外观 JSON 其他字段
- 货币、物品、消耗品、Buff 与存档
- 外观、光翼、会话和设备管理
- 好友关系、登录限制与处罚记录

### 任务与活动

- 每日任务可视化编辑：今天/明天难度选择、任务多选，不再手写配置 JSON
- 任务进度查询支持玩家名或 ID 搜索
- 任务状态更新支持进度、状态建议和可选高级 JSON
- 活动预览使用北京时间选择器，自动转换为官方毫秒时间戳
- 季节排期看板：进行中、即将开始、已排期、未排期
- 季节时间窗、任务集合和商店事件联动
- 保存前 YAML diff 预览
- 热重载校验，失败自动重启账号服务
- 活动日程、活动预览和静态数据

### 社交与审核

- 好友关系
- 社交动态与评论开关
- 内容审核队列：状态、作者、关键词、动态池筛选与批量隐藏/恢复
- 玩家举报与社交动态举报，支持举报队列筛选和分页
- 独立聊天归档与举报上下文联动
- 消息审核队列：270 条预置词表、谐音/变体匹配、P0/P1/P2 筛选、领取审核、玩家全部历史命中和官方接口封禁
- 违规/处罚统计、封禁中账号明细与解除、预置原因和小时/天时长创建处罚

### 消息与通知

- 单人消息、全服邮件、投递状态
- 消息模板和过期时间
- 单人 WebSocket 通知与全服广播
- MOTD 公告读写

### 平台运维

- 服务监控与错误统计
- QWD 节点、房间、玩家与推荐合并，支持强制合并
- 趋势报表
- 插件启用、停用与重载
- 维护模式、构建版本与烛火倍率
- 审计日志与操作记录

### 官方桥接

- 动作式 HTTP API
- 共享密钥认证与常量时间比较
- 玩家、货币、任务、活动、消息、社交、静态数据和 WebSocket 动作
- 批量动作分批执行，带内存保护和失败明细
- 写入动作审计日志

---

## 新手大礼包实现方式

新手大礼包不是客户端脚本，也不是 XYSky 二进制内置逻辑，而是 Admin 启动时创建的 SQLite 触发器和配置表。

### 配置表

[ensure_new_player_bundle_schema](app.py) 会创建：

| 表 | 作用 |
| --- | --- |
| `new_player_bundle_settings` | 总开关，`enabled=1` 时生效 |
| `new_player_bundle_items` | 要发放的物品名称 |
| `new_player_bundle_world` | 世界/关卡解锁名称和类型 |
| `new_player_bundle_wings` | 要发放的翅膀 |
| `new_player_bundle_collectibles` | 收集品名称和最高等级 |
| `new_player_bundle_grants` | 已领取标记，供动作修复插件识别 |

生产当前配置示例：

```text
items        1649
world         392
wings         128
collectibles  213
```

数量来自当前 `all_items.json`、`map_defs.json`、`CollectibleDefs.json` 和 [unlock_preset.json](unlock_preset.json)，升级数据文件后会变化。

### 发放链路

`users` 插入新玩家时触发：

```text
new_player_bundle_after_user_insert
```

触发条件：

```sql
COALESCE((SELECT enabled FROM new_player_bundle_settings WHERE id=1),0)=1
```

触发器直接写入：

- `new_player_bundle_grants`：标记该玩家属于礼包用户。
- `item_unlocks`：物品解锁，类型 `outfit`，来源 `spirit_unlock`，`ack=1`。
- `world_unlocks`：世界和关卡解锁，来源 `status_service`，`ack=1`，包含 `first_loaded_*` 标记。
- `wing_buffs`：配置的翅膀，并额外插入一个随机永久翼 `s_xxxx`。
- `collectibles`：所有配置收集品，`level=max_level`、`permanent_level=max_level`。
- `outfits`：发型改为 `298050356`、面具改为 `570479295`，即白鸟毕业装扮。

如果 `outfits` 行在 `users` 之后才创建，第二个触发器 `new_player_bundle_after_outfit_insert` 会补上白鸟装扮。

### 新号直接进遇境

当前效果不是单独改 XYSky 二进制，而是两部分共同作用：

1. 礼包写入 `world_unlocks` 中的 `first_loaded_Dawn`、`first_loaded_CandleSpace`、`first_loaded_HubReveal` 等关卡标记。
2. 客户端 `LevelSelect.lua` 中：

```lua
StartLevel = "CandleSpace"
HomeLevel = "CandleSpace"
TutorialStartLevel = "Dawn"
```

礼包标记让客户端认为教程/关卡已经完成，因此使用 `CandleSpace` 作为登录场景，直接进入遇境。关闭礼包后，新号通常会回到 `Dawn` 教程起点。

### 运营开关

后台入口：

```text
/admin/items
```

页面上的“开启新注册玩家一键满级白鸟套”对应 [items 路由](app.py) 中的 `new_player_bundle` 分支：

- 从物品、地图、收集品和 `unlock_preset.json` 重新生成配置表。
- 切换 `enabled`。
- 只影响之后新注册的玩家，不补发已有账号。

### 重要边界

- 这是 **Admin 直接写 SQLite 触发器**，不是官方 Repository API。
- 货币和魔法不在礼包触发器内；它们通过 Admin 的货币/魔法批量发放接口单独处理。
- 礼包只负责数据库数据；客户端动作菜单等级由 `new-player-emotes` 插件通过官方 `saveUserdataIfNewer` 修复。
- 不要手工 `UPDATE users` 模拟领取，否则会绕过触发器并造成数据不一致。

---

## 插件目录

所有 XYSky 插件统一放在 [plugins/](plugins/) 目录，和 Admin 应用分开维护：

```text
plugins/
├── admin-bridge.js
├── chat-commands.js
├── new-player-emotes.js
├── collectible-level-12.js
├── wax-yield.js
├── motd-manager.js
├── chat-filter.js
├── spam-scorer.js
├── spam-blocker.js
├── connection-logger.js
├── install.sh
└── README.md
```

安装方式：

```bash
sudo ./plugins/install.sh
```

脚本默认把 `plugins/*.js` 备份后安装到 `/opt/xysky/plugins`，再重启 `sky-xysky`。可用 `PLUGIN_DIR`、`PLUGIN_OWNER`、`PLUGIN_GROUP`、`PLUGIN_MODE` 和 `SKIP_RESTART=1` 调整。

插件用途、依赖、版本和安全说明见 [plugins/README.md](plugins/README.md)。完整部署顺序见 [docs/deployment-zh.md](docs/deployment-zh.md)。

---

## 客户端安装包接入（Android）

本节说明如何直接把**已授权的官方 split APK** 改成连接自部署服务器。方案不使用 hosts、DNS 劫持、root bind mount 或修改系统证书；只修改 ARM64 split 里的 `libBootloader.so` 原生域名引用，然后重新签署整套 split APK。

> 仅对你拥有或获授权测试的客户端和测试设备使用。修改后的安装包不再具有官方签名，可能失去 Google Play 更新、完整性校验或官方服务能力。不要把官方安装包或修改后的包公开分发。

### 适用范围

当前脚本只适用于：

```text
包名：com.tgc.sky.android
版本：0.35.6 (433304)
ABI：arm64-v8a
源文件：split_config.arm64_v8a.apk
源 SHA-256：51a779dc40918b9fae2c30cace96ea03ee6525324b234a22449445ea1365fb04
```

不同客户端版本的字符串槽和 ARM64 指令偏移不同。脚本会校验源文件 SHA-256；其他版本必须重新分析 `libBootloader.so`，不能直接复用偏移。

### 1. 准备工具和原始 split

需要：

- Python 3.8+
- Android SDK Build-Tools 中的 `apksigner`
- `adb`
- 原始官方 split APK 集合，至少包括 `base.apk`、`split_config.arm64_v8a.apk` 和该设备需要的资源 split
- 自己的签名 keystore

把整套 split 放到同一目录，不要只保留 `base.apk`：

```bash
mkdir -p build/splits build/signed
cp /path/to/official-splits/*.apk build/splits/
```

### 2. 修改 `libBootloader.so`

仓库提供 [tools/patch_android_bootloader.py](tools/patch_android_bootloader.py)。用法：

```bash
export HOST='https://sky.example'   # 换成你的公网 HTTP(S) 域名

python3 tools/patch_android_bootloader.py \
  --source build/splits/split_config.arm64_v8a.apk \
  --output build/splits/split_config.arm64_v8a.patched.apk \
  --host "$HOST"
```

脚本会：

1. 读取 split 中的 `lib/arm64-v8a/libBootloader.so`；
2. 替换官方账号/OTP/支持接口域名；
3. 修正引用这些字符串的 ARM64 `ADRP`/`ADD` 指令；
4. 保持 SO 大小和 ZIP 对齐，更新 ZIP CRC；
5. 生成同名 `.audit.json`，记录每个字符串和地址引用改动。

`--host` 必须带 `http://` 或 `https://`，不要带结尾斜杠，也不要填内部端口 `18080`。0.35.6 的保留槽位很短，`https://` 加域名总长度必须不超过 22 个字符；例如 `https://sky.example` 可以放进去，更长的域名需要使用更短的别名域名。

替换 patched split：

```bash
mv build/splits/split_config.arm64_v8a.apk \
   build/split_config.arm64_v8a.original.apk
cp build/splits/split_config.arm64_v8a.patched.apk \
   build/splits/split_config.arm64_v8a.apk
```

> 这个方案只修改 HTTP/HTTPS 入口。UDP 房间地址由服务端 `udp.uri` 下发，不在 APK 里写死；仍需保证服务端配置的公网 UDP 地址可达。

### 3. 重新签署全部 split

修改过任何一个 split 后，整套 split 必须使用同一个签名。先确认 keystore 和别名，再逐个签署：

```bash
export KS='release.keystore'
export KS_ALIAS='release'
export KS_PASS='keystore-password'
export KEY_PASS='key-password'

for apk in build/splits/*.apk; do
  name=$(basename "$apk")
  apksigner sign \
    --ks "$KS" \
    --ks-key-alias "$KS_ALIAS" \
    --ks-pass "pass:$KS_PASS" \
    --key-pass "pass:$KEY_PASS" \
    --out "build/signed/$name" \
    "$apk"
done

for apk in build/signed/*.apk; do
  apksigner verify --print-certs "$apk" >/dev/null || exit 1
done
```

如果 `base.apk` 原本带有官方签名，重新签署会改变整个应用的签名身份；Android 不会允许它覆盖安装官方版本。

### 4. 安装和验证

```bash
export DEVICE_SERIAL='你的设备序列号'
```

修改签名后必须先卸载官方版本；这会清空该应用的本地数据（服务器账号数据不受影响）：

```bash
adb -s "$DEVICE_SERIAL" uninstall com.tgc.sky.android || true
adb -s "$DEVICE_SERIAL" install-multiple -r build/signed/*.apk
adb -s "$DEVICE_SERIAL" shell dumpsys package com.tgc.sky.android \
  | grep -E 'versionName|versionCode'
```

启动后检查：

1. `https://你的域名` 使用 Android 信任的证书，不能是未安装 CA 的自签名证书；
2. 登录接口返回正常，不出现 502/504；
3. WebSocket 能连接并收到好友在线状态；
4. UDP 公网端口可达，能进入房间并看到其他玩家；
5. `adb logcat` 中没有持续的 TLS、WebSocket Upgrade 或 `libBootloader` 崩溃。

### 5. 回滚

回滚到官方包同样需要卸载修改版：

```bash
adb -s "$DEVICE_SERIAL" uninstall com.tgc.sky.android
adb -s "$DEVICE_SERIAL" install-multiple -r /path/to/official-splits/*.apk
```

### 常见错误

- **只改 `base.apk`**：当前客户端是 split APK 集合，缺少 ABI/资源 split 会无法启动或缺少地图。
- **只签一个 split**：所有 split 必须是同一签名，否则 `install-multiple` 失败。
- **域名太长**：0.35.6 的 native 字符串槽只有固定长度，超长会直接失败；换短域名。
- **把 UDP 地址填进 HTTP 域名**：HTTP/HTTPS 域名和 UDP `host:port` 是两套配置。
- **直接把官方 APK 公开分发**：修改包不具备官方签名，不应作为官方安装包传播。

---

## 系统架构

```mermaid
flowchart LR
    U[运营人员浏览器] --> N[Nginx / TLS]
    N --> A[Flask Admin Console]
    A --> S[(只读 SQLite 查询)]
    A --> C[OfficialClient]
    C -->|POST + X-Admin-Bridge-Secret| B[admin-bridge 插件]
    B --> R[XYSky Repository]
    B --> D[staticData / dailyQuest]
    B --> E[eventEngine]
    B --> W[WebSocket API]
    A -->|预览 / 备份 / 原子写入| F[season.yaml]
    A -->|event-reload| B
```

| 层 | 职责 |
| --- | --- |
| 浏览器 | 管理员登录、页面操作、轮询状态 |
| Nginx | TLS 终止、反向代理、安全响应头 |
| Flask Admin | 会话、CSRF、页面渲染、业务编排、监控采样 |
| OfficialClient | 本机桥接调用，读取共享密钥 |
| admin-bridge | 官方 API 适配、参数校验、审计日志 |
| XYSky | 玩家、任务、活动、消息、聊天、WebSocket 等核心能力 |

更完整的信任边界和失败处理见 [docs/architecture.md](docs/architecture.md)。

---

## 仓库结构

```text
skyline-admin-console/
├── app.py                       # Flask 应用、路由、监控和业务编排
├── trend_sampler.py             # 趋势采样器
├── moderation_terms.json        # 消息审核预置词表
├── unlock_preset.json           # 新手礼包解锁名称预设
├── official_client.py           # 本机 admin-bridge 客户端
├── season_editor.py             # 季节配置解析、预览和安全写入
├── templates/                   # Jinja 页面
├── static/                      # CSS 与浏览器脚本
├── plugins/
│   ├── admin-bridge.js          # 官方 API 桥接层
│   ├── chat-commands.js         # /指令聊天命令
│   ├── new-player-emotes.js     # 新手礼包动作等级修复
│   ├── collectible-level-12.js  # 一次性收集品等级维护
│   ├── wax-yield.js             # 烛火倍率
│   ├── motd-manager.js          # MOTD 管理
│   ├── chat-filter.js           # 聊天过滤
│   ├── spam-scorer.js           # 垃圾消息评分
│   ├── spam-blocker.js          # 垃圾消息拦截
│   ├── connection-logger.js     # 连接日志
│   ├── install.sh               # 一键备份、安装并重启
│   └── README.md                # 插件清单与安装说明
├── config/
│   └── settings.example.json    # 管理员认证配置样例
├── docker/
│   ├── entrypoint.sh            # Admin 容器入口（可选 TLS）
│   ├── qwd/                     # QWD 镜像（Dockerfile/config/entrypoint）
│   └── colorsky/                # ColorSky Rust UDP 镜像（Dockerfile/entrypoint）
├── deploy/
│   ├── xysky-admin.service      # systemd 单元
│   ├── xysky-db-*.service       # SQLite 备份与完整性检查
│   ├── xysky-db-*.timer         # 定时器
│   ├── xysky-admin-trends.*     # 趋势采样服务与定时器
│   └── nginx.conf.example       # TLS 反向代理样例
├── docs/
│   ├── architecture.md          # 架构与信任边界
│   ├── api.md                   # 桥接 API 参考
│   ├── bridge.md                # 桥接层安装、调用、扩展与排障
│   ├── deployment-zh.md         # 完整中文部署流程
│   ├── docker-zh.md             # Docker 部署流程
│   ├── release-2.1.0-zh.md      # 2.1.0 中文发布说明
│   ├── release-2.1.1-zh.md      # 2.1.1 中文发布说明
│   ├── release-2.3.0-zh.md      # 2.3.0 中文发布说明
│   ├── release-2.4.0-zh.md      # 2.4.0 中文发布说明
│   └── release-2.5.0-zh.md      # 2.5.0 中文发布说明
├── scripts/
│   ├── bootstrap_settings.py    # 生成密码哈希和会话密钥
│   ├── init_bridge_secret.py    # 生成桥接共享密钥
│   ├── db_maintenance.py        # SQLite 一致性备份与完整性检查
│   └── check.sh                 # 语法检查
├── .env.example
├── .env.docker.example
├── Dockerfile                  # Admin 镜像
├── docker-compose.yml          # Admin + QWD + ColorSky 编排
├── requirements.txt
├── CHANGELOG.md
├── SECURITY.md
├── CONTRIBUTING.md
├── NOTICE
└── LICENSE
```

---

## 环境条件

| 组件 | 版本 |
| --- | --- |
| Python | 3.12 |
| Flask | 3.1.3 |
| Gunicorn | 27.0.1 |
| python-dotenv | 1.2.4 |
| Node.js | 22（插件运行环境） |
| SQLite | 3 |
| XYSky 账号服务 | 支持插件 API 和 `eventEngine` 的 1.1.x 版本 |

生产环境还需要：

- 可写入的 XYSky 数据库、活动目录、静态数据目录和插件目录
- 可读取的玩家数据、物品目录和本地化文件
- `admin-bridge` 所需的共享密钥文件
- TLS 证书，或由反向代理提供 HTTPS

---

## 本地开发

本地开发用于界面调试、模板修改和桥接联调。管理后台启动时会检查数据库中的后台审计表，因此需要一份 XYSky SQLite 数据库。不要把生产数据库副本提交到版本库。

### 1. 创建虚拟环境

```bash
git clone <repository-url> skyline-admin-console
cd skyline-admin-console
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
```

### 2. 生成管理员配置

```bash
python scripts/bootstrap_settings.py --output config/settings.json
```

脚本会交互式读取密码，生成 scrypt 哈希和随机会话密钥，并以 `600` 权限写入配置文件。

### 3. 配置本地环境变量

```bash
cp .env.example .env
```

修改 `.env`：

```dotenv
XYSKY_ADMIN_CONFIG=config/settings.json
SESSION_COOKIE_SECURE=false
XYSKY_DATABASE=/path/to/your/sky.db
XYSKY_ITEM_CATALOG=/path/to/all_items.json
XYSKY_CONSUMABLE_DEFS=/path/to/consumable_defs.json
XYSKY_BUFF_DEFS=/path/to/buff_defs.json
XYSKY_CURRENCY_DEFS=/path/to/currency_defs.json
XYSKY_QUEST_DEFS=/path/to/quest_defs.json
XYSKY_LOCALIZABLE_STRINGS=/path/to/Localizable.strings
XYSKY_MAP_DEFS=/path/to/map_defs.json
XYSKY_COLLECT_DEFS=/path/to/CollectibleDefs.json
XYSKY_UNLOCK_PRESET=/path/to/unlock_preset.json
XYSKY_SEASON_FILE=/path/to/events/season.yaml
XYSKY_EVENT_DIR=/path/to/events
XYSKY_SEASON_RELOAD_STATE=/path/to/skyline-admin-state/season_reload.json
XYSKY_MOTD_FILE=/path/to/server/motd.json
XYSKY_PLUGIN_DIR=/path/to/plugins
XYSKY_WAX_YIELD_FILE=/path/to/server/wax_yield.json
XYSKY_BUILD_VERSION_FILE=/path/to/server/build_version.json
XYSKY_LOG_DIR=/path/to/logs
ADMIN_BRIDGE_SECRET_FILE=/path/to/server/admin_bridge.json
ADMIN_BRIDGE_HOST=127.0.0.1
ADMIN_BRIDGE_PORT=18080
```

### 4. 启动管理后台

```bash
flask --app app run --host 127.0.0.1 --port 8443
```

打开 `http://127.0.0.1:8443/admin/login`。

如果只调试页面，桥接调用会返回“官方接口不可用”；玩家、道具和日志页面仍需要对应数据文件才能完整展示。

### 5. 联调桥接插件

生成桥接密钥：

```bash
python scripts/init_bridge_secret.py --output /path/to/server/admin_bridge.json
```

把 `plugins/admin-bridge.js` 安装到 XYSky 插件目录，设置 `ADMIN_BRIDGE_SECRET_FILE`，重启账号服务，然后在 `.env` 中使用同一路径和端口。

---

## 生产部署

以下示例以 `/opt/skyline-admin` 作为管理后台目录，`/opt/xysky` 作为 XYSky 根目录。实际路径可通过环境变量调整。

### 1. 创建运行用户与目录

```bash
sudo useradd --system --home /opt/skyline-admin --shell /usr/sbin/nologin skyline
sudo install -d -m 750 -o skyline -g skyline /opt/skyline-admin
sudo install -d -m 750 -o skyline -g skyline /opt/skyline-admin/state
sudo install -d -m 750 -o root -g skyline /etc/skyline-admin
```

账号服务用户需要能够读取桥接密钥；管理后台用户需要能够读取同一密钥，并写入数据库、活动目录、静态数据目录和插件目录。可以通过同一运行用户、共享组或 ACL 实现最小权限。

### 2. 安装管理后台

```bash
sudo -u skyline git clone <repository-url> /opt/skyline-admin
cd /opt/skyline-admin
sudo -u skyline python3 -m venv .venv
sudo -u skyline .venv/bin/pip install --upgrade pip
sudo -u skyline .venv/bin/pip install -r requirements.txt
```

### 3. 配置管理员认证

```bash
sudo /opt/skyline-admin/.venv/bin/python /opt/skyline-admin/scripts/bootstrap_settings.py --output /etc/skyline-admin/settings.json
sudo chown root:skyline /etc/skyline-admin/settings.json
sudo chmod 640 /etc/skyline-admin/settings.json
```

生产环境保持 `SESSION_COOKIE_SECURE=true`。管理后台通过 HTTPS 访问。

### 4. 配置桥接密钥

```bash
sudo install -d -m 700 -o root -g skyline /opt/xysky/data/server
sudo /opt/skyline-admin/.venv/bin/python /opt/skyline-admin/scripts/init_bridge_secret.py --output /opt/xysky/data/server/admin_bridge.json
sudo chown root:skyline /opt/xysky/data/server/admin_bridge.json
sudo chmod 640 /opt/xysky/data/server/admin_bridge.json
```

账号服务用户必须能读取该文件。不要把密钥写入代码、环境变量示例或日志。

### 5. 安装 admin-bridge 插件

```bash
sudo install -m 640 -o root -g skyline plugins/admin-bridge.js /opt/xysky/plugins/admin-bridge.js
sudo systemctl restart sky-xysky
```

确认插件加载：

```bash
journalctl -u sky-xysky -n 100 --no-pager | grep admin-bridge
sudo -u skyline /opt/skyline-admin/.venv/bin/python - <<'PY'
from official_client import OfficialClient
print(OfficialClient('/opt/xysky/data/server/admin_bridge.json').call('health'))
PY
```

如果账号服务 HTTP 端口不是 `18080`，同步调整 `ADMIN_BRIDGE_PORT`。

### 6. 配置环境变量

```bash
sudo cp .env.example /etc/skyline-admin/admin.env
sudo chown root:skyline /etc/skyline-admin/admin.env
sudo chmod 640 /etc/skyline-admin/admin.env
```

至少确认：

```dotenv
XYSKY_ADMIN_CONFIG=/etc/skyline-admin/settings.json
ADMIN_BRIDGE_SECRET_FILE=/opt/xysky/data/server/admin_bridge.json
ADMIN_BRIDGE_HOST=127.0.0.1
ADMIN_BRIDGE_PORT=18080
SESSION_COOKIE_SECURE=true
```

### 7. 启动 systemd 服务

```bash
sudo cp deploy/xysky-admin.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now xysky-admin
sudo systemctl status xysky-admin --no-pager
```

检查日志：

```bash
journalctl -u xysky-admin -f
```

### 8. 配置 HTTPS 反向代理

参考 [deploy/nginx.conf.example](deploy/nginx.conf.example)，替换域名和证书路径：

```nginx
server {
    listen 443 ssl http2;
    server_name admin.example.com;
    ssl_certificate     /etc/letsencrypt/live/admin.example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/admin.example.com/privkey.pem;

    location / {
        proxy_pass http://127.0.0.1:8443;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

```bash
sudo nginx -t
sudo systemctl reload nginx
```

不要把 Gunicorn 的 `8443` 或桥接的 `18080` 直接暴露到公网。

Gunicorn 保持 `--workers 1`。批量发放和预览状态保存在进程内，多 worker 会导致会话状态不一致。

### 9. 验证部署

```bash
curl -I http://127.0.0.1:8443/admin/login
curl -I https://admin.example.com/admin/login
```

预期：

- `/admin/login` 返回 `200`
- 登录后 `/admin/` 返回 `200`
- 总览页 KPI 和服务状态可刷新
- `/admin/plugins` 能看到 `admin-bridge` 和当前插件列表
- `/admin/tasks/seasons` 能读取季节配置并生成预览
- 桥接写入动作在账号服务日志中有 `audit action=...` 记录

---

## 配置参考

### 环境变量

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `XYSKY_ADMIN_CONFIG` | `/opt/xysky-admin/settings.json` | 管理员认证配置路径 |
| `XYSKY_DATABASE` | `/opt/xysky/data/db/sky.db` | XYSky SQLite 数据库 |
| `XYSKY_ITEM_CATALOG` | `/opt/xysky/data/clients/all_items.json` | 物品目录 |
| `XYSKY_CONSUMABLE_DEFS` | `/opt/xysky/data/server/consumable_defs.json` | 消耗品定义 |
| `XYSKY_BUFF_DEFS` | `/opt/xysky/data/server/buff_defs.json` | Buff 定义 |
| `XYSKY_CURRENCY_DEFS` | `/opt/xysky/data/server/currency_defs.json` | 货币定义 |
| `XYSKY_QUEST_DEFS` | `/opt/xysky/data/server/quest_defs.json` | 任务定义 |
| `XYSKY_LOCALIZABLE_STRINGS` | `/opt/xysky/data/clients/lang/163/zh_cn/Localizable.strings` | 本地化字符串 |
| `XYSKY_MAP_DEFS` | `/opt/xysky/data/server/map_defs.json` | 地图定义 |
| `XYSKY_COLLECT_DEFS` | `/opt/xysky/data/clients/CollectibleDefs.json` | 收集品定义 |
| `XYSKY_UNLOCK_PRESET` | `/opt/xysky-admin/unlock_preset.json` | 解锁预设 |
| `XYSKY_SEASON_FILE` | `/opt/xysky/data/events/season.yaml` | 季节配置文件 |
| `XYSKY_EVENT_DIR` | `/opt/xysky/data/events` | 事件配置目录 |
| `XYSKY_SEASON_RELOAD_STATE` | `/opt/xysky-admin/state/season_reload.json` | 热重载标记 |
| `XYSKY_MOTD_FILE` | `/opt/xysky/data/server/motd.json` | MOTD 数据 |
| `XYSKY_PLUGIN_DIR` | `/opt/xysky/plugins` | 插件目录 |
| `XYSKY_WAX_YIELD_FILE` | `/opt/xysky/data/server/wax_yield.json` | 烛火倍率配置 |
| `XYSKY_TREND_DATABASE` | `/opt/xysky-admin/state/trends.db` | 独立趋势数据库 |
| `XYSKY_CHAT_ARCHIVE_DB` | `/opt/xysky-admin/state/chat_archive.db` | 独立聊天归档与审核命中数据库 |
| `XYSKY_MODERATION_TERMS_FILE` | `/opt/xysky-admin/moderation_terms.json` | 消息审核预置词表 |
| `XYSKY_MODERATION_CASE_LEASE` | `1800` | 审核案件领取锁定秒数 |
| `XYSKY_BUILD_VERSION_FILE` | `/opt/xysky/data/server/build_version.json` | 构建版本与维护模式 |
| `XYSKY_LOG_DIR` | `/opt/xysky` | 服务日志根目录 |
| `ADMIN_BRIDGE_SECRET_FILE` | `/opt/xysky/data/server/admin_bridge.json` | 桥接共享密钥 |
| `ADMIN_BRIDGE_HOST` | `127.0.0.1` | 桥接主机 |
| `ADMIN_BRIDGE_PORT` | `18080` | 桥接端口 |
| `QWD_MONITOR_HOST` | `127.0.0.1` | QWD 监控主机 |
| `QWD_MONITOR_PORT` | `1131` | QWD 监控端口 |
| `QWD_DEBUG_TOKEN` | 空 | QWD debug API token；启用 `debug.api_token` 时必填 |
| `SESSION_COOKIE_SECURE` | `true` | 是否只通过 HTTPS 发送会话 Cookie |
| `SESSION_LIFETIME_SECONDS` | `3600` | 管理员会话有效期 |

### settings.json

```json
{
  "ADMIN_USER": "admin",
  "PASSWORD_HASH": "scrypt:...",
  "SECRET_KEY": "64-character-random-hex"
}
```

`PASSWORD_HASH` 和 `SECRET_KEY` 应由 `scripts/bootstrap_settings.py` 生成，不要手工复用示例值。`SESSION_COOKIE_SECURE` 由环境变量控制，默认 `true`；仅本地 HTTP 调试时设为 `false`。

---

## 桥接层使用

`admin-bridge` 运行在 XYSky 账号服务进程内，用本机 HTTP 动作接口调用官方 Repository、staticData、dailyQuest、eventEngine 和 WebSocket API。

最小使用流程：

1. 把 `plugins/admin-bridge.js` 安装到 `/opt/xysky/plugins/`。
2. 用 `scripts/init_bridge_secret.py` 生成 `/opt/xysky/data/server/admin_bridge.json`。
3. 重启 `sky-xysky`，确认日志出现 `admin-bridge`。
4. 用 `curl -X POST` 携带 `X-Admin-Bridge-Secret` 调用 `health`。

完整安装、认证、动作示例、扩展方法和安全边界见 [docs/bridge.md](docs/bridge.md)。插件清单见 [plugins/README.md](plugins/README.md)。

## Admin Bridge API

桥接端点为：

```text
POST http://127.0.0.1:18080/plugin/admin-bridge/<action>
```

请求需要：

```http
Content-Type: application/json
X-Admin-Bridge-Secret: <shared secret>
X-Admin-Actor: <operator name>
```

示例：

```bash
curl -sS \
  -H "Content-Type: application/json" \
  -H "X-Admin-Bridge-Secret: $ADMIN_BRIDGE_SECRET" \
  -d '{"query":"player","limit":20,"offset":0}' \
  http://127.0.0.1:18080/plugin/admin-bridge/users-search
```

完整动作、响应结构和批量限制见 [docs/api.md](docs/api.md)；安装与使用流程见 [docs/bridge.md](docs/bridge.md)。

关键约束：

- 桥接只监听回环地址。
- 共享密钥至少 32 个字符。
- 未认证返回 `401`，未知动作返回 `404`。
- 写入动作记录审计日志。
- 静态数据写入必须携带 revision 指纹。
- 消息发送使用 `requestId` 幂等。
- 批量发放单批最多 50 个玩家。

---

## 安全模型

| 层面 | 措施 |
| --- | --- |
| 传输 | HTTPS 反向代理，Gunicorn 仅监听回环地址 |
| 认证 | 单管理员账号，scrypt 密码哈希，Secure/HttpOnly/SameSite Cookie |
| CSRF | 所有状态变更表单携带 CSRF token |
| 浏览器 | CSP、`X-Frame-Options`、`X-Content-Type-Options`、`Referrer-Policy` |
| 桥接 | 独立共享密钥、常量时间比较、仅回环 |
| 数据写入 | 参数校验、指纹校验、备份、原子替换、审计 |
| 系统 | 非 root 用户、systemd 沙箱、最小可写路径 |
| 仓库 | 不包含凭据、数据库、日志、TLS 私钥、玩家数据或游戏资源 |

部署时还应：

- 限制管理后台来源 IP 或接入 VPN
- 为 `/etc/skyline-admin` 和密钥文件设置最小权限
- 定期轮换管理员密码和桥接密钥
- 监控桥接 `401`、插件加载失败和异常写入
- 对数据库、活动配置和审计记录做加密备份

更多内容见 [SECURITY.md](SECURITY.md)。

---

## 运维手册

### 官方 API 写入边界

Admin 的玩家业务写入优先走 `admin-bridge`：

- 身高、体型、外观、光翼
- 货币、物品/收集品
- 好友关系、登录限制/解封
- 单人邮件、魔法、任务、活动和 WebSocket 通知

仍保留的直连 SQLite 写入仅限 Admin 自有审计/趋势数据、新手礼包触发器初始化，以及尚未提供官方动作的会话失效、举报状态和部分批量维护流程。新增功能必须先在 `admin-bridge` 暴露官方动作，再由 Admin 调用。

### 数据库加固

仓库提供 `scripts/db_maintenance.py` 和 `deploy/xysky-db-*.service` / `.timer`：

- 每 2 小时使用 SQLite Backup API 做一致性备份，默认保留 48 份。
- 每 15 分钟执行 `quick_check`，每周执行完整 `integrity_check` 和 `foreign_key_check`。
- 备份写入 `/opt/xysky/backups/auto`，不会复制运行中的主库和 WAL。
- 检查磁盘剩余空间，默认低于 10% 失败。

部署和验证步骤见 [docs/deployment-zh.md](docs/deployment-zh.md)。

### 备份

至少备份：

- XYSky SQLite 数据库及 WAL/SHM
- `season.yaml` 和活动目录
- `/etc/skyline-admin/settings.json`
- 桥接密钥文件
- 审计表和消息表

备份文件应加密，并与运行环境分离存放。

### 季节排期

1. 打开 `/admin/tasks/seasons`。
2. 选择季节、开始时间、结束时间和快捷时长。
3. 查看预览差异和目标任务集合。
4. 确认保存。
5. 后台依次执行备份、原子写入、热重载和文档校验。
6. 热重载校验失败时自动重启账号服务。

保存后客户端通常需要重新登录以刷新季节状态。

### 审计

敏感写入会出现在：

- XYSky 服务日志：`[Plugin:admin-bridge] audit action=...`
- 管理后台数据库中的管理员审计表
- 系统日志：`journalctl -u xysky-admin`

### 健康检查

```bash
systemctl is-active xysky-admin sky-xysky
curl -I http://127.0.0.1:8443/admin/login
journalctl -u xysky-admin -n 100 --no-pager
```

---

## 故障排查

### 页面提示“官方接口不可用”

检查：

```bash
systemctl is-active sky-xysky
ls -l /opt/xysky/plugins/admin-bridge.js
ls -l /opt/xysky/data/server/admin_bridge.json
journalctl -u sky-xysky -n 100 --no-pager | grep admin-bridge
```

确认 `ADMIN_BRIDGE_SECRET_FILE`、`ADMIN_BRIDGE_PORT` 与账号服务一致。

### 桥接返回 401

- 密钥文件不存在或格式不是 `{"secret":"..."}`
- 管理后台与插件读取了不同的密钥文件
- 密钥长度不足 32 个字符

### 季节预览提示配置已变化

配置文件在预览和保存之间被其他进程修改。刷新页面，重新预览后再保存。

### 季节保存后提示热重载失败

后台会自动回退重启账号服务。检查：

```bash
journalctl -u sky-xysky -n 100 --no-pager
journalctl -u xysky-admin -n 100 --no-pager
```

确认 `season.yaml` 可解析、任务集合存在且账号服务有权限读取。

### 监控页不刷新

- 检查 CSP 是否包含 `connect-src 'self'`
- 检查 `/admin/api/monitor` 是否返回 `200`
- 检查浏览器控制台和反向代理超时

### 登录后立即退出

本地 HTTP 环境下 `SESSION_COOKIE_SECURE=true` 会导致浏览器不发送 Cookie。仅本地开发时设置：

```dotenv
SESSION_COOKIE_SECURE=false
```

生产环境保持 `true`。

---

## 升级与回滚

升级前：

```bash
sudo systemctl stop xysky-admin
sudo cp -a /opt/skyline-admin /opt/skyline-admin.backup.$(date +%Y%m%d-%H%M%S)
sudo cp -a /opt/xysky/data/events /opt/xysky/backups/events.$(date +%Y%m%d-%H%M%S)
sudo -u skyline .venv/bin/pip install -r requirements.txt
sudo systemctl start xysky-admin
```

回滚时恢复代码目录、依赖环境和配置备份。若升级涉及数据库结构或活动格式，先在预发布环境验证。

---

## 上游项目与致谢

### XYSky UDP

[that-sky-project/that-sky-xysky-udp](https://github.com/that-sky-project/that-sky-xysky-udp) 是面向 Sky 私服的开源 UDP 实时房间服务端，提供加入、关卡、移动、权威选举、QWD 集成和游戏消息中继等能力。

Skyline Admin Console 的管理后台和桥接插件面向 XYSky 账号服务插件 API 设计，不修改上游二进制。上游 UDP 项目与本项目均遵循 AGPL-3.0。

### 依赖项目

- [Flask](https://flask.palletsprojects.com/)
- [Gunicorn](https://gunicorn.org/)
- [Node.js](https://nodejs.org/)
- [SQLite](https://www.sqlite.org/)

### 商标

Sky: Children of the Light 是 thatgamecompany 的商标。本项目与 thatgamecompany 无关联。

---

## 贡献

提交前运行：

```bash
./scripts/check.sh
```

不要提交凭据、生产地址、玩家数据、日志、数据库、TLS 私钥或备份。详细约定见 [CONTRIBUTING.md](CONTRIBUTING.md)。

安全问题的报告方式见 [SECURITY.md](SECURITY.md)。

---

## 许可证

本项目使用 GNU Affero General Public License v3.0。完整文本见 [LICENSE](LICENSE)，上游归属见 [NOTICE](NOTICE)。

如果你的服务基于修改后的本项目对外提供网络服务，需要按照 AGPL-3.0 向该服务的用户提供对应源代码。
