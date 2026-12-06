# 子账号与权限

主管理员（`settings.json` 里的 `ADMIN_USER`）可以在「子账号管理」创建子账号，并按模块分配权限。

## 权限模型

权限按模块划分，子账号只能使用被勾选的模块：

```text
dashboard   总览（所有已登录账号默认拥有）
players     玩家中心：玩家搜索、资料、身高、货币、物品、Buff、会话
tasks       任务与活动：每日任务、任务进度、季节排期、活动、季节投票、静态数据
social      社交与审核：内容审核、举报、聊天归档、消息审核、行为审核、违规处罚、好友关系
messages    消息中心：单人消息、全服邮件、消息状态、MOTD、魔法邮件、全服邮件
notify      实时通知：单人 WebSocket、全服广播
plugins     官方插件与官方操作面板
monitor     服务监控、服务重启
logs        服务日志
nodes       节点管理
trends      趋势报表
```

「子账号管理」只属于主管理员，不出现在可分配列表里。

## 数据

子账号存在 `ADMIN_STATE_DB`（默认 `/opt/xysky-admin/state/admin.db`）：

```sql
admin_accounts(account_id, username, password_hash, display_name,
               role, permissions, enabled, created_at, created_by, last_login_at)
```

- `role` 固定为 `sub`，主管理员不落库
- `permissions` 为 JSON 数组
- 密码使用 Werkzeug scrypt 哈希，最少 8 位

## 服务端强制校验

权限不是靠隐藏菜单，而是在每个请求上判定：

```text
请求进入
  → 已登录？
  → 命中 PUBLIC_PATHS（/、/vote、/admin/login、/admin/logout）？放行
  → 路径映射到权限模块（PERMISSION_PREFIXES）
  → 未映射的 /admin 路径 → 403（fail closed）
  → 子账号：会话里的权限集合不含该模块 → 403
  → /admin/admins 只允许 role=admin
```

子账号的权限在每次请求时都会从数据库重新读取，因此：

```text
调整权限  立即生效，无需重新登录
禁用账号  下一次请求即跳转登录页
删除账号  同上
```

## 操作

```text
新建      账号、初始密码、显示名、权限
修改      显示名、权限、启用状态
重置密码  单独操作
删除      直接移除记录
审计      创建/更新/重置密码/删除都会写入 admin_audit_events（action=admin_account）
```

主管理员账号名被占用，子账号不能与 `ADMIN_USER` 同名。

## 验证

```bash
# 子账号访问未授权模块
curl -s -o /dev/null -w '%{http_code}\n' --cookie "$COOKIE" https://<域名>/admin/players
# 预期 403

# 直接调用未授权写入接口（不依赖页面入口）
curl -s -o /dev/null -w '%{http_code}\n' -X POST --cookie "$COOKIE" -d 'csrf_token=<token>' https://<域名>/admin/seasons/save
# 预期 403
```


## 封禁审批

子账号在任何入口执行封禁都不会直接生效，而是生成一条封禁申请，由主管理员确认：

```text
玩家资料页「设置登录限制」
举报处理「登录限制」
消息审核「确认封禁」
违规 / 处罚「创建处罚（类型=登录封禁）」
```

子账号提交后：

```text
写入 ban_requests(status=pending)
提示「已提交封禁申请，等待主管理员确认」
不修改举报状态、不修改审核案件状态、不下发 infraction
```

主管理员在「封禁申请」页面审批：

```text
批准 → 下发登录封禁（infraction-create）
      举报来源：举报标记为已处理
      消息审核来源：对应案件置为已处理并记录封禁到期时间
驳回 → 仅记录结果，不影响玩家
```

子账号可以查看自己提交的申请及结果，但没有批准/驳回按钮；直接调用审批接口返回 403。

申请来源与引用：

```text
user         玩家资料页，source_ref 为空
report       举报处理，source_ref = report_id
chat         消息审核，source_ref = case_id
infraction   违规/处罚创建，source_ref 为空
```

数据表：

```sql
ban_requests(request_id, requester, target_user, reason, hours,
             source, source_ref, status, created_at,
             decided_by, decided_at, decision_note, infraction_id)
```

`hours` 为空表示永久封禁。

## 注意

- 没有「超级子账号」这种角色，子账号无法访问子账号管理，也无法给自己提权
- 登录已有失败次数限制（同 IP 5 分钟内 5 次）
- 建议按最小权限分配；需要临时提权时改权限即可，改完立即生效
