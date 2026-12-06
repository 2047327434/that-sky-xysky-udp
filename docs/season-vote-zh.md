# 季节返场投票

玩家在公开页面投票选择想返场的季节，后台按票数把最高票季节排到次日 00:00 起 24 小时。

## 入口

```text
公开投票页   https://<域名>/vote
后台统计页   任务与活动 → 季节投票
```

公开页不需要登录，后台页需要管理员会话。

## 投票规则

```text
必填：游戏内完整 ID（UUID）
校验：ID 必须存在于玩家库，格式不符或不存在直接拒绝
限制：同一 ID 每天一票
限制：同一 IP 每天一票（按天、按北京时区）
防刷：同一 IP 每分钟最多提交 6 次
```

投票记录写入独立库 `/opt/xysky-admin/state/season_vote.db`：

```sql
season_votes(vote_id, player_id, season, vote_date, ip_hash, created_at)
UNIQUE(player_id, vote_date)
UNIQUE(ip_hash, vote_date)
```

IP 只保存 HMAC 哈希，不落原文。`vote_date` 使用北京时间 `YYYY-MM-DD`。

> 同一 NAT 后的多名玩家共用出口 IP 时，只有第一票能成功。这是「单 IP 每天一票」的直接结果；如需放宽，可去掉 `UNIQUE(ip_hash, vote_date)` 并在代码中移除对应校验。

## 后台统计

- 今日票数、明日候选、累计票数、排期状态
- 今日排行：季节、今日票数、累计票数
- 按日统计：最近 7 / 14 / 30 天，每天列出有票的季节

最高票计算：票数优先，票数相同取季节序号更小的一个。

## 一键排期

点击「提交第 N 季排期」后：

```text
目标季节      season_08 ~ season_32（以 season.yaml 实际存在为准）
时间窗口      次日 00:00 至次日 24:00（北京时间，1440 分钟）
写入方式      复用 season_editor 的 select 动作，只改目标季节锚点、主事件窗口与商店窗口
安全保障      写入前备份、原子替换、eventEngine 重载、快照校验，失败自动回滚
审计          记录到后台审计事件 season_vote_schedule
```

排期数据格式与手动排期完全一致，因此可以随时在「季节排期」页面查看或手动覆盖。

## Nginx

公开页需要反代到管理后台：

```nginx
location /vote {
    proxy_pass https://127.0.0.1:8443;
    proxy_ssl_verify off;
    proxy_set_header Host $http_host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto https;
}
```

`/vote` 的 POST 不参与管理后台的 CSRF 校验，改用签名 nonce（1 小时有效、绑定 IP 哈希）防止跨站提交。


## 备份

投票库现在纳入状态库自动备份：

```text
systemd   xysky-state-backup.timer（每两小时）
脚本      scripts/backup_state_dbs.py
目录      /opt/xysky/backups/state
保留      每个库 48 份
```

手动备份：

```bash
sudo /opt/xysky-admin/venv/bin/python /opt/xysky-admin/scripts/backup_state_dbs.py \
  --db /opt/xysky-admin/state/season_vote.db --dir /opt/xysky/backups/state
```

> 不要直接 `DELETE FROM season_votes` 做测试清理。SQLite 会复用空闲页，删掉的行通常无法恢复。需要验证写入时请先备份，或把 `XYSKY_SEASON_VOTE_DB` 指向临时库后再启动测试实例。

## 排障

| 现象 | 检查 |
| --- | --- |
| 打开 `/vote` 502 | nginx 是否配置 `/vote` 反代、`xysky-admin` 是否运行 |
| 提交提示页面过期 | 非签名 nonce、超过 1 小时或出口 IP 变化 |
| 提交提示 ID 不存在 | 玩家 ID 必须是 UUID 且在 `users` 表中 |
| 提交提示当前网络已投 | 同出口 IP 当天已有票 |
| 一键排期失败 | 检查事件引擎日志；失败会自动回滚，可手动到「季节排期」重排 |
