# Skyline Admin Console 2.1.0 发布说明

发布日期：2026-12-04

本版本把生产环境正在使用的 Skyline Admin、任务与活动改造、全部自制插件和桥接层文档合并进仓库，便于重新部署和二次开发。

## 重点更新

### 任务与活动可视化

- 每日任务新增可视化编辑页，不再要求手写 `todayCustomQuests` 配置 JSON。
- 今天 / 明天分别选择难度和任务，任务支持按名称搜索、多选。
- 保存仍调用官方 `daily-config`。
- 任务进度查询支持玩家名/ID 搜索。
- `quest-update` 增加进度字段，任务状态改为可选建议，`userData` 降为高级可选项。
- 活动预览的时间改为北京时间 `datetime-local`，由后端自动转换为毫秒时间戳；留空表示当前时间。

### Admin 完整同步

- `app.py`、`templates/`、`static/`、`season_editor.py`、`official_client.py` 同步生产版本。
- 新增 `templates/tasks_daily.html`。
- 新增 `trend_sampler.py` 和 `unlock_preset.json`。
- 保留仓库原有的 `.env` 配置能力，没有把生产路径硬编码回仓库版本。

### 自制插件

仓库现在包含生产使用的全部插件：

```text
plugins/admin-bridge.js
plugins/chat-commands.js
plugins/new-player-emotes.js
plugins/collectible-level-12.js
plugins/wax-yield.js
plugins/motd-manager.js
plugins/chat-filter.js
plugins/spam-scorer.js
plugins/spam-blocker.js
plugins/connection-logger.js
```

插件说明见 `plugins/README.md`。

### 新手礼包与动作修复

- 新手礼包触发器每次启动先 `DROP` 再重建，避免旧定义残留。
- 新号额外获得一个随机永久翼 `s_xxxx`。
- 礼包仍直接写入 SQLite 官方表；这是当前实现的已知边界，后续可以迁移到注册事件 + 官方 Repository。
- `new-player-emotes` v1.0.2 在连接和断开后多次重试动作等级修复。

### 数据库加固

- 新增 `scripts/db_maintenance.py`，使用 SQLite Backup API 生成一致性快照。
- 新增 `xysky-db-backup.timer`，每 6 小时备份，默认保留 14 份。
- 新增每日 `quick_check` 和每周完整 `integrity_check` / `foreign_key_check`。
- 检查磁盘剩余空间，默认低于 10% 视为失败。

### 部署与新手礼包文档

- README 增加新手大礼包配置表、SQLite 触发器、白鸟装扮、随机永久翼和“直接进遇境”的数据链路说明。
- 新增 `plugins/install.sh`，统一备份、安装全部插件并重启账号服务。
- 新增 `docs/deployment-zh.md`，覆盖 Admin、桥接、插件、systemd、Nginx、验证、升级回滚和故障排查。

### 桥接层文档

新增 `docs/bridge.md`，包含：

- 桥接层定位与请求路径
- 安装、密钥和 systemd 重启
- 认证头、请求/响应格式
- 玩家、任务、活动、消息等常用动作示例
- 写入动作限制与审计
- 新增桥接动作的方法
- 插件清单、安全边界和故障排查

## 升级步骤

1. 备份当前 Admin 和插件：

```bash
sudo cp -a /opt/xysky-admin /opt/xysky-admin.bak-$(date +%Y%m%d-%H%M%S)
sudo cp -a /opt/xysky/plugins /opt/xysky/plugins.bak-$(date +%Y%m%d-%H%M%S)
```

2. 更新 Admin 源码和模板：

```bash
sudo rsync -a --exclude settings.json --exclude state --exclude venv \
  ./ /opt/xysky-admin/
```

3. 安装需要的插件，至少保留 `admin-bridge`：

```bash
sudo install -m 640 -o root -g skyline plugins/admin-bridge.js /opt/xysky/plugins/admin-bridge.js
sudo systemctl restart sky-xysky
```

4. 重启 Admin：

```bash
sudo systemctl restart xysky-admin
sudo systemctl is-active sky-xysky xysky-admin
```

5. 验证：

```bash
journalctl -u sky-xysky -n 100 --no-pager | grep -E "Load [0-9]+ Plugins|admin-bridge"
curl -sS -X POST -H "X-Admin-Bridge-Secret: $ADMIN_BRIDGE_SECRET" \
  http://127.0.0.1:18080/plugin/admin-bridge/health
```

再打开 Admin：

```text
/admin/tasks/daily
/admin/tasks/preview
/admin/tasks/progress
```

## 兼容性

- Python 3.12
- Flask 3.1
- Gunicorn 27
- Node.js 22
- XYSky 插件 API 1.1.x
- Admin Bridge 2.0.0

## 注意事项

- 不要提交 `settings.json`、`admin_bridge.json`、TLS 私钥、数据库、日志、备份或玩家数据。
- `admin-bridge` 的 `18080` 不要暴露公网。
- 插件没有沙箱，只安装可信代码。
- 新手礼包仍然依赖 SQLite 触发器；如果坚持全部业务走官方 API，需要改为插件注册事件发放。
- 批量操作仍应低峰期执行，并遵守插件的单批上限和内存保护。
- `collectible-level-12` 是一次性维护插件，不需要时可以移除并重启账号服务。
