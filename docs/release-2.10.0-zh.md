# Skyline Admin Console 2.10.0 发布说明

发布日期：2026-12-06

本版本新增玩家行为监测与行为审核队列，并统一「社交与审核」整组页面的布局。

## 新增

### 行为监测插件

`plugins/behavior-watch.js`：

- 独立数据库 `/opt/xysky-admin/state/behavior_watch.db`，与聊天归档同风格，保留 7 天，每 6 小时清理
- 采集来源：
  - `onPlayerChat`：聊天刷屏、重复内容
  - `onPlayerConnect`：连接抖动（只记录，不进入队列）
  - `POST /account/set_friends`、`POST /account/set_friend_statues`：社交骚扰
  - `POST /account/send_message`：消息轰炸
- 规则与阈值可通过 `/opt/xysky/data/server/behavior_rules.json` 调整
- 风险分累计后分级：≥50 P0、≥25 P1、≥12 P2，进入待审核队列

### 行为审核

- 后台新增「行为审核」：队列筛选、领取、释放、处理与驳回，领取锁定 30 分钟
- 案件详情展示风险分、分类汇总、7 天事件时间线与相关举报
- 举报处理页与玩家资料页展示近 7 天行为摘要
- 支持人工标记疑似开挂，标记直接进入待审核队列
- 举报联动：被举报次数按每次 12 分计入风险分

### 桥接动作

```text
behavior-player   读取玩家 7 天事件、分类权重与案件状态
behavior-flag     人工标记，写入行为库并进入待审核队列
```

`admin-bridge` 版本升到 2.1.0。

## 界面

- 新增共享页签组件 `templates/_social_nav.html`，社交与审核七个页面顺序统一：内容审核、举报处理、聊天归档、消息审核、行为审核、违规 / 处罚、好友关系
- 筛选区统一为自适应网格，桌面 2–4 列、手机单列，操作按钮独立成行
- 指标卡统一为 `overview-kpis`，聊天归档同步改造
- 分页统一为「摘要 + 上一页 / 下一页」结构
- 举报卡片把聊天上下文与行为摘要折叠，列表高度明显下降
- 人工标记改为独立折叠卡片，去掉多余分隔线
- 移动端：边距收紧、按钮 44px、页签单行横滚、宽表格横滚、长文本不溢出

## 兼容性

- XYSky 插件 API 1.1.x，Node.js 22
- 行为库为新增文件，不影响既有 `sky.db` 与 `chat_archive.db`
- 移除插件即可停止采集，后台页面隐藏导航即可下线

## 升级

```bash
sudo install -m 640 plugins/behavior-watch.js /opt/xysky/plugins/behavior-watch.js
sudo install -m 640 plugins/admin-bridge.js /opt/xysky/plugins/admin-bridge.js
sudo install -m 640 app.py /opt/xysky-admin/app.py
sudo install -m 644 templates/*.html /opt/xysky-admin/templates/
sudo install -m 644 static/style.css /opt/xysky-admin/static/style.css
sudo systemctl restart sky-xysky
sudo systemctl restart xysky-admin
```

行为库会在插件首次启动时自动创建。如需调整阈值，创建 `/opt/xysky/data/server/behavior_rules.json` 后重启账号服务。
