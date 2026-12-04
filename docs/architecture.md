# 架构说明

## 1. 目标

Skyline Admin Console 为 XYSky 兼容服务端提供独立的运营入口。项目将浏览器侧管理界面、服务端业务操作和 XYSky 账号服务隔离开：

- 浏览器只与管理后台通信。
- 管理后台通过受保护的本地 HTTP 桥接调用 XYSky 官方插件 API。
- 账号服务不直接暴露管理接口到公网。
- 数据库、日志、活动配置和玩家数据不进入代码仓库。

## 2. 组件

| 组件 | 路径 | 职责 |
| --- | --- | --- |
| Flask 管理后台 | `app.py` | 登录、会话、CSRF、页面渲染、监控采样、业务编排 |
| 官方 API 客户端 | `official_client.py` | 读取桥接密钥，向本机 `admin-bridge` 发送带认证的请求 |
| 季节排期编辑器 | `season_editor.py` | 解析和修改 `season.yaml`，校验时间窗、任务集合和商店事件 |
| 管理模板 | `templates/` | 服务端渲染的 Jinja 页面 |
| 静态资源 | `static/` | 样式、轮询、图表和交互脚本 |
| 账号服务插件 | `plugins/` | `admin-bridge` 暴露动作式官方 API；其余插件负责聊天命令、新手动作修复、烛火倍率、MOTD、过滤、垃圾评分和连接日志 |
| 桥接说明 | `docs/bridge.md` | 安装、认证、动作示例、扩展方法和安全边界 |
| 部署模板 | `deploy/` | systemd 与 Nginx 示例 |

## 3. 请求路径

### 3.1 普通读写

```text
Browser
  -> HTTPS / Nginx
  -> Flask session + CSRF
  -> OfficialClient
  -> POST http://127.0.0.1:18080/plugin/admin-bridge/<action>
  -> admin-bridge.js
  -> XYSky Repository / staticData / dailyQuest / eventEngine / api.ws
```

管理后台不会把桥接密钥发送到浏览器。密钥由 `admin-bridge` 在每次请求时从本机文件读取，并使用常量时间比较。

### 3.2 季节排期

季节排期采用可审计的文件级工作流，因为它需要一次性调整主事件、任务集合、商店窗口和互斥季节：

```text
Browser
  -> 预览 diff
  -> 配置指纹校验
  -> 备份 season.yaml
  -> 临时文件 + fsync + 原子替换
  -> admin-bridge event-reload
  -> 读取 eventEngine.readDoc() 校验
  -> 校验通过：记录热重载标记
  -> 校验失败：回退重启账号服务
```

热重载标记位于 `SEASON_RELOAD_STATE`，用于区分“文件已写入”和“事件引擎已加载”。

## 4. 信任边界

| 边界 | 控制 |
| --- | --- |
| 公网到管理后台 | TLS、登录会话、Secure/HttpOnly/SameSite Cookie、CSRF、CSP |
| 管理后台到桥接插件 | 仅回环地址、共享密钥、独立请求头、超时 |
| 桥接插件到账号服务 | XYSky 插件 API，不修改上游二进制 |
| 管理后台到数据库 | 只读连接用于查询；业务写入优先通过桥接 API |
| 管理后台到活动文件 | 原子写入、备份、指纹校验、热重载后校验 |
| 管理后台到操作系统 | systemd 沙箱、非 root 用户、最小可写路径 |

## 5. 数据归属

仓库不包含以下内容：

- 玩家数据库、WAL/SHM、聊天记录、举报和审计记录
- 游戏资源、物品目录和本地化文件
- `unlock_preset.json` 是运营侧解锁名称配置，不含玩家数据；它随 Admin 源码发布
- 账号服务二进制、插件运行时和 `node_modules`
- 生产插件配置、桥接密钥和运行状态
- TLS 私钥、证书、桥接密钥、管理员密码哈希
- 生产日志、备份、导出文件和监控历史

部署时由运营方提供上述数据，并通过环境变量指向实际路径。

## 6. 失败处理

- 桥接请求失败：页面显示可读错误，不写入生产数据。
- 预览指纹不匹配：拒绝保存并要求重新预览。
- 季节写入后热重载失败：自动回退重启账号服务。
- 批量发放中断：批次状态保留在服务端会话中，可继续或取消。
- 监控采样失败：保留上次值并显示连接异常，不清空面板。

## 7. 兼容性

- Python 3.12
- Flask 3.1
- Gunicorn 27
- Node.js 22（账号服务插件运行环境）
- XYSky 账号服务插件 API v1.1.x
- SQLite 3

上游协议和账号服务实现可能变化。升级 XYSky 前应先在预发布环境验证桥接动作和事件文档结构。
