# Skyline Admin Console 2.1.1 发布说明

发布日期：2026-12-04

本版本是 2.1.0 的发布与运维补丁，把部署文档、统一插件安装和数据库维护能力正式纳入发布。

## 重点更新

### 部署流程

新增 `docs/deployment-zh.md`，覆盖：

- Admin、桥接密钥和全部插件的安装
- systemd、Nginx 和权限配置
- 部署验证、升级回滚和故障排查
- 新手礼包与数据库检查项

### 数据库加固

- 新增 `scripts/db_maintenance.py`。
- 每 6 小时通过 SQLite Backup API 生成一致性备份，默认保留 14 份。
- 每天执行 `quick_check`，每周执行完整 `integrity_check` 和 `foreign_key_check`。
- 检查磁盘剩余空间，默认低于 10% 失败。
- 新增 `xysky-db-*.service` 和 `xysky-db-*.timer`。

### 文档

- README 增加新手大礼包实现方式和数据库加固说明。
- 插件统一放在 `plugins/`，提供 `plugins/install.sh` 和插件清单。

## 升级步骤

```bash
cd /opt/xysky-admin
sudo install -m 755 scripts/db_maintenance.py /opt/xysky-admin/scripts/db_maintenance.py
sudo cp deploy/xysky-db-*.service deploy/xysky-db-*.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now xysky-db-backup.timer xysky-db-check.timer xysky-db-integrity.timer
sudo systemctl start xysky-db-backup.service
sudo systemctl start xysky-db-check.service
```

## 验证

```bash
systemctl list-timers --all | grep xysky-db
journalctl -u xysky-db-backup.service -n 20 --no-pager
journalctl -u xysky-db-check.service -n 20 --no-pager
ls -lh /opt/xysky/backups/auto
```

当前生产验证结果：

```text
journal_mode=wal
synchronous=FULL
quick_check=ok
integrity_check=ok
foreign_key_violations=0
users=190
```

## 注意

- 数据库备份使用 SQLite Backup API，不使用运行中的普通文件复制。
- 备份和检查只保护数据恢复能力；Admin 和插件的直连写入仍应逐步收敛到官方 API。
- 恢复数据库前应停止 `sky-xysky`，并同时处理 `-wal`、`-shm` 文件。
