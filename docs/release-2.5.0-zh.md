# Skyline Admin Console 2.5.0 发布说明

发布日期：2026-12-05

本版本将“违规 / 处罚”页面从原始接口表单改为运营化工作台，提供违规统计、处罚统计、封禁中账号明细、直接解封和预置处罚选项。

## 重点更新

### 违规与处罚统计

新增 `/admin/social/infractions` 运营页面：

- 处罚记录总数
- 封禁中账号数和生效中封禁记录数
- 生效中处罚总数
- 警告中数量
- 已过期、已解除处罚数量
- 近 30 天新增处罚数量
- 按处罚类型分类统计

### 封禁中账号

- 展示当前仍生效的登录封禁明细
- 显示玩家、原因、创建时间、剩余时间和到期时间
- 提供“解除封禁”操作，通过官方 `infraction-revoke` 执行
- 时间按北京时间显示，剩余时长按小时/天展示

### 创建处罚

创建表单不再暴露原始接口参数，改为预置选项：

- 处罚类型：登录封禁 / 警告
- 原因：聊天辱骂 / 骚扰、发布违禁内容、涉及未成年人安全、诈骗 / 交易风险、作弊 / 外挂、广告 / 刷屏、其他违规
- 时长：1/6/24 小时、3/7/30/365 天、永久
- 不再要求管理员填写原始时间戳或自由文本原因

创建和解封均通过官方桥接执行：

- `infraction-create`
- `infraction-revoke`

写入操作继续记录管理员审计事件。

### 查询与分页

- 支持按玩家、状态和处罚类型筛选
- 支持按生效中、已过期、已解除筛选
- 处罚明细按每页 50 条分页
- 无原始 `_ops_panel`，不会在页面直接展示底层接口表单

## 桥接层

`admin-bridge` 新增只读动作：

```text
infractions-summary
```

返回处罚统计数据、封禁中账号明细和最近处罚记录。旧的 `infractions`、`infraction-create`、`infraction-revoke` 动作保持兼容。

## 升级步骤

```bash
cd /opt/xysky-admin
sudo cp app.py app.py.bak
sudo cp plugins/admin-bridge.js plugins/admin-bridge.js.bak

sudo install -m 640 app.py /opt/xysky-admin/app.py
sudo install -m 640 plugins/admin-bridge.js /opt/xysky/plugins/admin-bridge.js
sudo install -m 640 templates/social_infractions.html /opt/xysky-admin/templates/social_infractions.html

sudo systemctl restart sky-xysky
sudo systemctl restart xysky-admin
```

## 验证

```bash
systemctl is-active sky-xysky xysky-admin
curl -sk -o /dev/null -w '%{http_code}\n' https://127.0.0.1:8443/admin/social/infractions
```

登录后台后确认：

- 统计卡片显示处罚总量、封禁中账号、警告和过期/解除数量
- 封禁中账号明细可见，解除按钮可用
- 创建处罚只能选择预置类型、原因和小时/天时长
- 页面不出现原始时间戳输入或 `infraction-create` 接口表单
- 生效中的登录封禁可执行解封

## 已知限制

- 原因和处罚类型目前为固定预置列表，暂未提供后台词条管理
- 历史记录的原始原因文本仍会按原值展示
- “永久”使用远期到期时间表达，底层官方接口没有独立的永久标记
- 本轮未对真实玩家执行创建处罚或解封操作

## 对应标签

`admin-console-v2.5.0`
