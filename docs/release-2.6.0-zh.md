# Skyline Admin Console 2.6.0 发布说明

发布日期：2026-12-05

本版本将 Admin 对 XYSky 主库的剩余写入迁移到官方桥接，并把审计记录迁出主库；同时定位并修复了 WAL/SHM 被删除的根因，从而彻底移除了 WAL 拦截层。

## 重点更新

### WAL 拦截层根因修复（数据库不再崩溃）

定位到 `sky.db-wal` / `sky.db-shm` 被删除的真正根因：三个自定义插件硬编码了 `/opt/xysky/data/db/sky.db`，并用 `node:sqlite`（第二套 SQLite 运行时）直接打开主库，open/close 触发 sidecar 删除，造成 WAL split-brain。

修复后三个插件不再直开主库：

- `chat-commands`：光翼名单改从 `map_defs.json`（`wing_buff`）读取
- `new-player-emotes`：白鸟装扮判定改用官方 `playerDataRepository.getOutfit`
- `collectible-level-12`：改为 no-op（一次性迁移已完成）

修复后主库只有 XYSky 主进程的一组 fd（`sky.db` / `-wal` / `-shm`），无 `(deleted)`，WAL 拦截 shim 已不再需要。

### 官方桥接动作扩展

`admin-bridge` 新增写入动作：

```text
progress-operation   修改玩家进度（物品 / 世界 / 收集品）
unlock-batch         一键补齐玩家预设进度
session-revoke-all   失效玩家全部会话
magic-send           发放魔法并发送通知
social-state         更新社交内容状态
```

Admin 对应页面全部改走上述官方仓库方法，不再直写主库：

- 玩家进度修改
- 一键解锁
- 全部会话失效
- 魔法邮件发放
- 全服邮件（走既有 `message-broadcast`）
- 社交内容隐藏 / 恢复

### 审计记录迁出主库

`admin_audit_events` 迁移到独立库：

```text
/opt/xysky-admin/state/admin.db
```

通过新增 `XYSKY_ADMIN_STATE_DB` 环境变量配置，默认路径如上。原主库中的历史审计记录已一次性迁入。

### Admin 主库只读化与停服保护

- Admin 普通主库连接改为只读 `mode=ro`
- XYSky 运行时跳过主库建表 / 触发器初始化
- 单会话失效、举报状态回写、注册礼包开关这三个官方仓库暂无对应写方法的操作，在 XYSky 运行时改为停服保护，避免继续直写主库

### 总览“有效在线”改官方接口

总览页“有效在线”不再查询 SQLite `player_status`，改读官方 `admin-bridge` 的 `online` 动作（官方 WebSocket 在线连接）；官方读取失败时显示 `—`，不回退数据库旧值。

## 升级步骤

```bash
cd /opt/xysky-admin
sudo install -m 640 app.py /opt/xysky-admin/app.py
sudo install -m 640 templates/social.html /opt/xysky-admin/templates/social.html
sudo install -m 640 plugins/admin-bridge.js /opt/xysky/plugins/admin-bridge.js
sudo install -m 640 plugins/chat-commands.js /opt/xysky/plugins/chat-commands.js
sudo install -m 640 plugins/new-player-emotes.js /opt/xysky/plugins/new-player-emotes.js
sudo install -m 640 plugins/collectible-level-12.js /opt/xysky/plugins/collectible-level-12.js

sudo systemctl restart sky-xysky
sudo systemctl restart xysky-admin
```

## 验证

```bash
systemctl is-active sky-xysky xysky-admin
curl -sk -o /dev/null -w '%{http_code}\n' https://127.0.0.1:8443/admin/
```

## 数据安全说明

本版本不再需要 WAL 拦截 shim。若需回滚，可恢复对应的 systemd drop-in 后重启；但建议优先保留插件修复，因为那是根因。
