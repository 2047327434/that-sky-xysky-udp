# Skyline Admin Console 2.3.0 发布说明

发布日期：2026-12-05

本版本新增 QWD 节点与房间管理、完整的社交审核工作区、独立的聊天归档与举报联动，并收紧数据库巡检和趋势采样链路。

## 重点更新

### QWD 节点管理

新增 `/admin/nodes` 页面：

- 展示节点连接、排空、房间数量、玩家数、容量、负载与最后心跳
- 展开查看房间和玩家 telemetry 信息
- 按照源房间有人、目标未满、合并后不超容量、等级匹配优先的规则给出推荐
- 通过 QWD `/debug/move` 执行强制合并，不打开或写入主数据库
- 合并请求使用登录会话和 CSRF 校验，并检查源/目标房间、容量和排空状态

监控页面同时覆盖 `19133-19162` 的 30 个 UDP 房间。QWD debug API 可通过 `QWD_DEBUG_TOKEN`、`QWD_MONITOR_HOST` 和 `QWD_MONITOR_PORT` 配置。

### 社交审核

- 内容审核工作区：全部内容、已隐藏、有举报、今日新增 KPI
- 状态、作者、关键词、动态池筛选，以及最新/最早/举报数排序
- 批量隐藏/恢复，最多 100 条，写入审计事件
- 举报队列：待处理/已处理/已驳回/全部 KPI，举报人、被举报玩家、动态 ID、说明关键词筛选
- 内容审核与举报处理页面互相跳转，并保留筛选参数

### 聊天归档与举报联动

- `admin-bridge` 监听官方 `onPlayerChat` 事件，归档到独立数据库 `/opt/xysky-admin/state/chat_archive.db`
- 不修改 `/account/chat/send` 或其他官方聊天接口
- 归档保留 30 天，启动、写入时以及每 6 小时清理过期记录
- 后台聊天页从独立归档库读取，玩家筛选同时匹配发送者和接收者
- 举报处理页显示被举报玩家近期聊天；举报引用的消息按消息 ID 或消息文本高亮
- 举报页可直接跳转到该玩家最近 30 天的完整聊天记录

### 聊天命令

`chat-commands` 更新到 `1.8.6`：

- `/指令 货币 活动代币 <数量>` 使用当前活动货币配置，配置来源为 `server/chat_commands_event.json`
- 货币领取仍使用官方 Repository 写入和官方 WebSocket `inbox_attachment.update_currency`
- 永久光翼上限从 13 提升到 128，总光翼上限为 256
- 保留 `/指令 货币 全部`、季节蜡烛别名和 99,999 货币上限

### 数据库与趋势

- `quick_check` 从每天调整为每 15 分钟一次
- 一致性备份从每 6 小时调整为每 2 小时一次，保留 48 份
- 趋势采样改由独立的 `xysky-admin-trends.timer` 执行，写入 `/opt/xysky-admin/state/trends.db`
- 趋势指标通过官方 `admin-bridge` 的 `metrics` 动作读取，不再打开主数据库采样
- 新增 `QWD_DEBUG_TOKEN` 等环境变量示例

## 升级步骤

```bash
cd /opt/xysky-admin
sudo cp app.py app.py.bak
sudo cp plugins/admin-bridge.js plugins/admin-bridge.js.bak

# 部署代码、模板、静态资源和插件
sudo install -m 640 app.py /opt/xysky-admin/app.py
sudo install -m 640 templates/*.html /opt/xysky-admin/templates/
sudo install -m 640 static/*.css static/*.js /opt/xysky-admin/static/
sudo install -m 640 plugins/admin-bridge.js /opt/xysky/plugins/admin-bridge.js
sudo install -m 640 plugins/chat-commands.js /opt/xysky/plugins/chat-commands.js

# 安装数据库与趋势定时器
sudo cp deploy/xysky-db-*.service deploy/xysky-db-*.timer /etc/systemd/system/
sudo cp deploy/xysky-admin-trends.service deploy/xysky-admin-trends.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now xysky-db-backup.timer xysky-db-check.timer xysky-admin-trends.timer

sudo systemctl restart sky-xysky
sudo systemctl restart xysky-admin
```

`QWD_DEBUG_TOKEN` 只应写入生产环境变量或受保护的 env 文件，不要提交到仓库。启用趋势定时器前，先确认 `/opt/xysky-admin/state` 可写。

## 验证

```bash
systemctl is-active sky-xysky xysky-admin
systemctl list-timers --all | grep -E 'xysky-db|xysky-admin-trends'
journalctl -u sky-xysky -n 80 --no-pager | grep -E 'chat archive|Load [0-9]+ Plugins'
curl -sk -o /dev/null -w '%{http_code}\n' https://127.0.0.1:8443/admin/nodes
```

聊天归档数据库：

```bash
sqlite3 /opt/xysky-admin/state/chat_archive.db \
  'PRAGMA quick_check; SELECT COUNT(*), MAX(sent_at) FROM chat_archive;'
```

主数据库：

```bash
sqlite3 /opt/xysky/data/db/sky.db \
  'PRAGMA quick_check; SELECT COUNT(*) FROM player_chat_archive;'
```

升级后应确认：

- `/admin/nodes` 可读取 QWD 节点；强制合并按钮在未选择房间时禁用
- `/admin/social` 和 `/admin/reports` 返回 200
- `/admin/chat-messages` 能看到新归档消息，并可按玩家 ID 筛选
- 旧 `player_chat_archive` 不再被后台读取；如需清理旧记录，先备份再执行
- 主库 `quick_check` 为 `ok`

## 已知限制

- 聊天归档依赖官方 `onPlayerChat` 事件；插件通过 `api.ws.sendChat` 主动发送的消息不会进入归档
- 强制合并只调用 QWD `/debug/move`，不修改玩家等级、货币或存档；跨等级或地图实例的客户端表现仍需实际房间验证
- QWD 节点 WebSocket 的注册鉴权仍应继续加固，建议使用网络层白名单或私有网络
- 首次使用真实玩家执行合并前，建议选择低人数、非跨等级房间，并准备重进房间的回退流程

## 对应标签

`admin-console-v2.3.0`
