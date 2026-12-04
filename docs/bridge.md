# Admin Bridge 使用说明

`admin-bridge` 是运行在 XYSky 账号服务进程内的官方插件，用动作式 HTTP 接口把官方 Repository、staticData、dailyQuest、eventEngine 和 WebSocket API 暴露给本机管理后台。

它不是游戏协议代理，也不对外提供公网 API。默认只监听本机回环地址，供 Flask Admin 调用。

## 1. 组件位置

```text
Flask Admin
  -> OfficialClient
  -> POST http://127.0.0.1:18080/plugin/admin-bridge/<action>
  -> plugins/admin-bridge.js
  -> XYSky 官方 Repository / staticData / dailyQuest / eventEngine / api.ws
```

关键文件：

| 文件 | 作用 |
| --- | --- |
| `plugins/admin-bridge.js` | 桥接插件本体 |
| `/opt/xysky/data/server/admin_bridge.json` | 共享密钥文件，内容为 `{"secret":"..."}` |
| `official_client.py` | Admin 侧调用客户端 |
| `docs/api.md` | 动作与参数参考 |

## 2. 安装

```bash
sudo install -d -m 700 -o root -g skyline /opt/xysky/data/server
sudo install -m 640 -o root -g skyline plugins/admin-bridge.js /opt/xysky/plugins/admin-bridge.js
```

如果还没有共享密钥：

```bash
sudo /opt/skyline-admin/.venv/bin/python /opt/skyline-admin/scripts/init_bridge_secret.py \
  --output /opt/xysky/data/server/admin_bridge.json
sudo chown root:skyline /opt/xysky/data/server/admin_bridge.json
sudo chmod 640 /opt/xysky/data/server/admin_bridge.json
```

账号服务运行用户必须能读取密钥文件。不要把密钥写入代码、`.env.example`、日志或聊天记录。

安装插件后重启账号服务：

```bash
sudo systemctl restart sky-xysky
journalctl -u sky-xysky -n 100 --no-pager | grep admin-bridge
```

确认插件加载：

```bash
curl -sS -X POST \
  -H "X-Admin-Bridge-Secret: $ADMIN_BRIDGE_SECRET" \
  http://127.0.0.1:18080/plugin/admin-bridge/health
```

## 3. 认证与请求格式

所有动作都使用 `POST`：

```http
POST /plugin/admin-bridge/<action>
Content-Type: application/json
X-Admin-Bridge-Secret: <shared secret>
X-Admin-Actor: <operator name>
```

- 缺少或错误的密钥返回 `401`。
- 未知动作返回 `404`。
- 业务参数校验失败返回 `400`。
- 成功响应：

```json
{"ok": true, "data": {}}
```

- 失败响应：

```json
{"ok": false, "error": "可读错误"}
```

`X-Admin-Actor` 用于写入动作审计，建议填写管理员用户名或工单号。

## 4. 常用动作

完整动作表见 [api.md](api.md)。常用示例：

### 玩家搜索

```bash
curl -sS -X POST \
  -H "Content-Type: application/json" \
  -H "X-Admin-Bridge-Secret: $ADMIN_BRIDGE_SECRET" \
  -d '{"query":"player","limit":20,"offset":0}' \
  http://127.0.0.1:18080/plugin/admin-bridge/users-search
```

### 每日任务配置

```bash
curl -sS -X POST \
  -H "Content-Type: application/json" \
  -H "X-Admin-Bridge-Secret: $ADMIN_BRIDGE_SECRET" \
  -d '{"config":{"todayDifficulty":"fair","todayCustomQuests":[]}}' \
  http://127.0.0.1:18080/plugin/admin-bridge/daily-config
```

Admin 页面会把难度和任务转成这个结构，不需要手工写 JSON。

### 活动预览

桥接层直接接收毫秒时间戳；Admin 页面使用北京时间选择器并自动转换：

```bash
curl -sS -X POST \
  -H "Content-Type: application/json" \
  -H "X-Admin-Bridge-Secret: $ADMIN_BRIDGE_SECRET" \
  -d '{"doc":{},"at":1796404800000}' \
  http://127.0.0.1:18080/plugin/admin-bridge/event-preview
```

### 任务进度

```bash
curl -sS -X POST \
  -H "Content-Type: application/json" \
  -H "X-Admin-Bridge-Secret: $ADMIN_BRIDGE_SECRET" \
  -d '{"userId":"<uuid>","questId":"pickup_30_wax","progress":1,"status":"completed","userData":{}}' \
  http://127.0.0.1:18080/plugin/admin-bridge/quest-update
```

### 全服消息

```bash
curl -sS -X POST \
  -H "Content-Type: application/json" \
  -H "X-Admin-Bridge-Secret: $ADMIN_BRIDGE_SECRET" \
  -d '{"requestId":"<unique-id>","subject":"维护通知","body":"今晚 23:00 维护","expiresAt":1796404800}' \
  http://127.0.0.1:18080/plugin/admin-bridge/message-broadcast
```

## 5. 写入动作的约束

- 写入动作会记录到账号服务插件审计日志。
- 批量发放单次最多 50 个玩家；全服发放按 `offset` / `limit` 分批。
- 静态数据写入必须携带当前 `revision` 指纹，避免覆盖并发修改。
- 消息使用 `requestId` 防止重复投递。
- 玩家 ID、文本长度、数组长度和数值范围在插件侧校验。
- 桥接不执行任意命令，不按请求读取任意文件路径。

## 6. 新增桥接动作

在 `plugins/admin-bridge.js` 中：

1. 把动作加入 `writes` 集合（只读动作不需要）。
2. 在 `handlers` 中实现动作，调用官方 API，不要直接拼 SQL。
3. 进行参数校验和边界限制。
4. 重启 `sky-xysky`，用 `health` 确认动作可见。
5. 同步更新 `docs/api.md`。

示例：

```js
'my-action': async body => {
  const userId = await userExists(uid(body));
  await db.someRepository.someOfficialMethod(userId, string(body.value, '值', 128));
  return db.someRepository.getSomeValue(userId);
},
```

## 7. 仓库内含插件

| 插件 | 版本 | 作用 |
| --- | --- | --- |
| `admin-bridge.js` | 2.0.0 | 管理后台官方 API 桥接层 |
| `chat-commands.js` | 1.6.0 | `/指令` 聊天命令：在线、公告、时间、资料、签到、身高、光翼 |
| `new-player-emotes.js` | 1.0.2 | 修复新手礼包玩家的动作菜单等级 |
| `collectible-level-12.js` | 1.0.0 | 一次性维护：把 `level=6 / permanent_level=12` 的收集品写成 12/12，运行后无匹配行 |
| `wax-yield.js` | 4.0.0 | 烛火倍率读取与结算 |
| `motd-manager.js` | 1.0.0 | MOTD 文件管理 |
| `chat-filter.js` | 1.0.0 | 聊天过滤 |
| `spam-scorer.js` | 1.0.0 | 垃圾消息评分 |
| `spam-blocker.js` | 1.0.0 | 垃圾消息拦截 |
| `connection-logger.js` | 1.0.0 | 连接日志 |

插件没有沙箱，只应安装可信代码。`api.route` 注册的接口不会自动继承账号服务登录校验，必须自行校验密钥或签名。

## 8. 安全边界

- 桥接只监听 `127.0.0.1`，不要把 `18080` 暴露到公网。
- Admin 的 HTTPS 入口与桥接端口分离。
- 密钥文件权限保持 `640` 或更严格，属主为 root、属组为账号服务运行组。
- 不要在日志中打印密钥、密码、Token 或玩家隐私数据。
- 插件写入前先做参数校验；批量操作必须分批并保留失败明细。
- 变更桥接动作后先在预发布环境验证，再部署生产。

## 9. 故障排查

| 现象 | 检查 |
| --- | --- |
| `Connection refused` | `sky-xysky` 是否运行、插件是否加载、端口是否为 18080 |
| `401` | 密钥文件是否存在、Admin 与插件是否读取同一路径 |
| `404 unknown action` | 插件版本是否包含该动作，是否重启账号服务 |
| `400` | 请求字段类型、范围或必填项不匹配 |
| Admin 显示官方接口不可用 | 先调用 `health`，再检查账号服务日志和桥接密钥权限 |
| 写入无效果 | 查账号服务审计日志和官方 Repository 返回 |

## 10. 版本与兼容性

- Admin Bridge：`2.0.0`
- XYSky 插件 API：`1.1.x`
- Node.js：22
- 上游协议或账号服务升级后，先验证 `health`、读取动作和一条低风险写入动作。
