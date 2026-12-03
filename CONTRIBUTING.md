# 贡献指南

## 提交前检查

```bash
./scripts/check.sh
```

该脚本执行 Python 语法检查和插件 JavaScript 语法检查。

## 代码约定

- Python 使用 4 空格缩进，遵循现有 Flask 路由和模板结构。
- JavaScript 使用 2 空格缩进，保持插件 API 的参数校验风格。
- 新页面沿用现有导航分组、CSS 变量和响应式断点。
- 业务写入优先通过 `admin-bridge` 动作完成。
- 不在仓库中提交凭据、生产地址、玩家数据、日志、数据库或备份。

## 变更记录

面向用户的行为变化、配置变化、安全修复和兼容性调整应写入 `CHANGELOG.md`。版本号遵循语义化版本。

## 提交信息

建议使用：

```text
feat: add player search filter
fix: handle expired bridge secret
docs: clarify systemd permissions
```
