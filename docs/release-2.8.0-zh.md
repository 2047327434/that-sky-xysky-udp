# Skyline Admin Console 2.8.0 发布说明

发布日期：2026-12-06

本版本补齐了游戏内华为账号绑定，同时把「任务与活动」「季节排期」「玩家消息」三个运营面按官方接口重做，并修掉一批显示与状态残留问题。

## 新增

### 华为账号绑定插件

- 新增 `plugins/account-link.js`，接管官方未实现的 `POST /account/link_external`。
- 校验链：会话校验 → 类型限制 → 华为 JWKS 验签（RS256）→ `iss`/`aud`/`exp` → `player_id` 与 `sub` 一致 → 冲突检测 → 官方 `userBindRepository` 写入。
- 只支持 Huawei；Steam 绑定需要 Steam Web API publisher key，未实现。
- 完整说明见 [huawei-login-zh.md](huawei-login-zh.md)。

### 桥接层新增运营动作

| 动作 | 用途 |
| --- | --- |
| `daily-stats` | 今日每日任务各任务的进行中/已完成/已领取/已失败人数 |
| `daily-schedule` | 当前每日任务阵容，附带地点与完成条件 |
| `player-tasks-reset` | 一键把某玩家所有进行中任务置为失败 |
| `player-tasks-expire` | 一键清理某玩家过期任务 |
| `quest-detail` / `quest-completions` | 单任务详情与完成历史 |
| `quest-reset` / `quest-collect` / `quest-expire` / `quest-fail-dailies` | 任务状态维护 |
| `event-schedule-at` | 指定时间的活动排期 |
| `event-preview-schedule` | 活动状态解析（生效/即将开始/已结束） |
| `season-progress` | 补季节进度 |

### 玩家消息关键词搜索

- `/admin/chat-messages` 新增 `q` 参数，按消息内容搜索，可与时间范围、玩家 ID 组合。
- 对 `\`、`%`、`_` 做转义，避免被当成通配符；分页链接保留关键词。

## 改进

### 每日任务页

- 新增「当前任务阵容」看板：任务、地点、完成条件、各状态人数。
- 顶部提供「重新生成今日阵容」按钮。

### 任务进度页

- 字段修正：显示任务名而不是实例 UUID，并补充类型、状态、完成条件、到期时间。
- 写操作从接口表单改为「一键重置 / 一键清理」按钮。

### 活动日程与活动预览

- 两者统一为运营视图：选择北京时间，展示正在生效、即将开始、已结束的活动。
- 不再要求运营填写活动 JSON；修改配置仍走编辑 YAML 后重载。

### 季节排期

- 改为官方写法：`anchors` + `anchor`/`offset` + `duration`（分钟），不再写绝对 `at`。
- 所有 `season_apXX` 任务集合保持 `enabled: true`，不再靠关闭集合切换季节。
- 切季只改目标季节的锚点、主事件窗口和商店事件，不再自动结束其他季节。
- 清空季节改为缩短 `duration` 到当前时刻；未来季节则把窗口移到过去，避免残留占位时间。
- 保存后由事件引擎重载；重载未通过则回滚文件并再次重载，不再重启账号服务。

## 修复

- 操作结果提示在页面上永久残留的问题：结果改为渲染一次后清除。
- 季节保存后的校验改为比较 `anchor`/`offset`/`duration` 快照，避免因不再写 `at` 而误判重载失败。
- `event-write` 明确报错：多文件事件配置不支持整份保存。

## 移除

- 移除构建在 `season_finalize` 上的响应改写尝试。该做法会让客户端判定请求非法，已完整回滚，不再提供。

## 升级步骤

```bash
git pull
pip install -r requirements.txt          # 新增 PyYAML
sudo ./plugins/install.sh                # 备份并安装全部插件（含 account-link.js）
sudo systemctl restart sky-xysky xysky-admin
```

> `plugins/install.sh` 会重启账号服务。若只想新增绑定插件，可单独安装：

```bash
sudo install -m 640 plugins/account-link.js /opt/xysky/plugins/account-link.js
sudo systemctl restart sky-xysky
```

## 验证

- 插件日志出现 `account-link -> POST /account/link_external`，插件总数正确。
- 游戏内绑定华为成功时，日志出现 `account-link bound Huawei user=<user_id>`，`users_binds` 新增对应记录。
- 任务与活动四个页面返回 200，每日任务页显示阵容与完成率。
- 玩家消息页关键词搜索命中正确，`%`、`_` 按字面量匹配。
- 季节排期保存后事件引擎重载成功，`getSchedule` 中目标季节窗口与设置一致。

## 已知限制

- Steam 绑定未实现，需要 Steam Web API publisher key。
- 解绑接口 `/account/unlink_external` 仍未实现。
- 活动与季节配置仍是多文件 YAML，只能编辑文件后重载，不支持在线整份保存。
