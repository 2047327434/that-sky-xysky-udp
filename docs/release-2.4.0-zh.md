# Skyline Admin Console 2.4.0 发布说明

发布日期：2026-12-05

本版本新增玩家消息主动审核系统，并为聊天归档加入预置违禁词命中、管理员领取审核和官方接口封禁能力。

## 重点更新

### 消息审核队列

- 新增 `/admin/chat-moderation` 页面，侧边栏“社交与审核”下增加“消息审核”入口。
- 所有违禁词命中只写入审核队列，**不会自动隐藏、删除或修改任何聊天消息**。
- 按 P0/P1/P2 分级，可按等级、分类、状态、玩家 ID 和消息关键词筛选。
- 审核案件按玩家聚合，显示命中次数、涉及消息数、最高等级、最近命中词和领取状态。
- 领取案件后锁定 30 分钟，可查看该玩家最近 30 天的全部命中内容，并执行释放、确认处理、驳回或封禁。

### 预置词表

仓库新增 `moderation_terms.json`，当前预置 270 条词条，覆盖：

- 国家领导人、涉政人物和事件
- 涉黄、未成年相关
- 毒品、枪支、诈骗、赌博、暴力等违法犯罪
- 辱骂和自伤
- 常见谐音、变体、繁体词和部分缩写

词表部署到 `/opt/xysky-admin/moderation_terms.json`，由 `admin-bridge` 在启动时加载。匹配会做 NFKC 归一化、大小写、空白、标点和零宽字符处理；英文缩写使用单词边界，降低普通单词误命中。

### 归档与扫描

- 复用独立聊天归档库 `/opt/xysky-admin/state/chat_archive.db`。
- 新增 `moderation_terms`、`moderation_hits`、`moderation_cases` 表。
- `admin-bridge` 监听官方 `onPlayerChat`，在消息归档后同步扫描词表。
- 启动后会回填最近 30 天的已有归档消息。
- 审核命中、案件和聊天证据最多保留 30 天；后台按 30 天窗口查询。

### 封禁

- 封禁通过官方 `admin-bridge` 的 `infraction-create` 执行，不直接写主数据库。
- 审核页支持 1 天、7 天、30 天、365 天和永久；永久使用远期到期时间。
- 封禁、处理和驳回写入主库审计事件。

## 配置

新增环境变量：

```bash
XYSKY_MODERATION_TERMS_FILE=/opt/xysky-admin/moderation_terms.json
XYSKY_MODERATION_CASE_LEASE=1800
```

`XYSKY_MODERATION_CASE_LEASE` 是领取锁定秒数，默认 30 分钟。

## 升级步骤

```bash
cd /opt/xysky-admin
sudo cp app.py app.py.bak
sudo cp plugins/admin-bridge.js plugins/admin-bridge.js.bak

sudo install -m 640 app.py /opt/xysky-admin/app.py
sudo install -m 640 plugins/admin-bridge.js /opt/xysky/plugins/admin-bridge.js
sudo install -m 640 moderation_terms.json /opt/xysky-admin/moderation_terms.json
sudo install -m 640 templates/*.html /opt/xysky-admin/templates/
sudo install -m 640 static/style.css /opt/xysky-admin/static/style.css

sudo systemctl restart sky-xysky
sudo systemctl restart xysky-admin
```

归档库需要可写；首次启动会创建审核表并导入词表。不要将词表或审核数据库提交玩家隐私数据。

## 验证

```bash
systemctl is-active sky-xysky xysky-admin
grep -E 'moderation terms|chat archive enabled|Load [0-9]+ Plugins' /opt/xysky/xysky.log | tail
curl -sk -o /dev/null -w '%{http_code}\n' https://127.0.0.1:8443/admin/chat-moderation
```

审核库：

```bash
sqlite3 /opt/xysky-admin/state/chat_archive.db \
  'SELECT COUNT(*) FROM moderation_terms; SELECT COUNT(*) FROM moderation_hits; SELECT COUNT(*) FROM moderation_cases;'
```

验证应确认：

- 命中消息仍在聊天归档中可见，没有被自动隐藏
- 审核页可按 P0/P1/P2 筛选并领取案件
- 领取后能看到该玩家最近 30 天的全部命中内容
- 驳回、处理和封禁按钮只对领取人可用
- 封禁通过官方桥接执行并写入审计

## 已知限制

- 词表是预置文件，后台尚未提供词条增删、分级或启停界面
- 谐音和缩写无法穷举；当前首条生产命中可能出现正常语义（例如“爆炸”），需要管理员人工判断
- 聊天归档和审核证据均为 30 天保留期，超过后无法在后台恢复
- 封禁“永久”使用远期到期时间，建议先在测试账号验证客户端表现
- 本轮未对真实玩家执行封禁操作

## 对应标签

`admin-console-v2.4.0`
