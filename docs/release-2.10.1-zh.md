# Skyline Admin Console 2.10.1 发布说明

发布日期：2026-12-06

本版本补齐运行时数据目录，让新环境不必手工猜测插件依赖哪些文件。

## 新增

- `data/server/*.example.json`：后台与插件使用的配置模板
  - `admin_bridge.json`：桥接共享密钥
  - `wax_yield.json`：烛火结算倍率
  - `behavior_rules.json`：行为监测阈值与观测路由
  - `chat_commands_event.json`：`/指令 货币` 的活动代币字段
  - `chat_commands_checkin.json`：签到状态初始结构
  - `motd.json`：登录前公告
  - `build_version.json`：维护模式开关
- `scripts/init_data_dir.py`：按模板补齐 `/opt/xysky/data`，只创建缺失文件，首次生成桥接密钥，支持 `--dry-run`
- `docs/data-zh.md`：数据目录说明、禁止提交清单、初始化步骤

## 变更

- `.gitignore` 排除 `data/*` 与 `data/server/*`，只保留说明与 `*.example.json`
- `README.md` 文档索引加入运行时数据目录说明

## 使用

```bash
sudo scripts/init_data_dir.py --root /opt/xysky/data --admin-state /opt/xysky-admin
```

已有配置不会被覆盖；`admin_bridge.json` 首次创建时写入 32 字节随机密钥，权限 640。

## 说明

官方静态数据（`currency_defs.json`、`buff_defs.json`、`map_defs.json`、`clients/*`、`events/*`）与玩家数据库由账号服务自身产生，仓库只记录路径，不提供副本。
