# 新手大礼包实现方式

本文说明 `new-player-emotes` 插件与新手礼包的发放链路。内容原位于 README，现单独归档。

新手大礼包不是客户端脚本，也不是 XYSky 二进制内置逻辑，而是 Admin 启动时创建的 SQLite 触发器和配置表。

### 配置表

[ensure_new_player_bundle_schema](app.py) 会创建：

| 表 | 作用 |
| --- | --- |
| `new_player_bundle_settings` | 总开关，`enabled=1` 时生效 |
| `new_player_bundle_items` | 要发放的物品名称 |
| `new_player_bundle_world` | 世界/关卡解锁名称和类型 |
| `new_player_bundle_wings` | 要发放的翅膀 |
| `new_player_bundle_collectibles` | 收集品名称和最高等级 |
| `new_player_bundle_grants` | 已领取标记，供动作修复插件识别 |

生产当前配置示例：

```text
items        1649
world         392
wings         128
collectibles  213
```

数量来自当前 `all_items.json`、`map_defs.json`、`CollectibleDefs.json` 和 [unlock_preset.json](unlock_preset.json)，升级数据文件后会变化。

### 发放链路

`users` 插入新玩家时触发：

```text
new_player_bundle_after_user_insert
```

触发条件：

```sql
COALESCE((SELECT enabled FROM new_player_bundle_settings WHERE id=1),0)=1
```

触发器直接写入：

- `new_player_bundle_grants`：标记该玩家属于礼包用户。
- `item_unlocks`：物品解锁，类型 `outfit`，来源 `spirit_unlock`，`ack=1`。
- `world_unlocks`：世界和关卡解锁，来源 `status_service`，`ack=1`，包含 `first_loaded_*` 标记。
- `wing_buffs`：配置的翅膀，并额外插入一个随机永久翼 `s_xxxx`。
- `collectibles`：所有配置收集品，`level=max_level`、`permanent_level=max_level`。
- `outfits`：发型改为 `298050356`、面具改为 `570479295`，即白鸟毕业装扮。

如果 `outfits` 行在 `users` 之后才创建，第二个触发器 `new_player_bundle_after_outfit_insert` 会补上白鸟装扮。

### 新号直接进遇境

当前效果不是单独改 XYSky 二进制，而是两部分共同作用：

1. 礼包写入 `world_unlocks` 中的 `first_loaded_Dawn`、`first_loaded_CandleSpace`、`first_loaded_HubReveal` 等关卡标记。
2. 客户端 `LevelSelect.lua` 中：

```lua
StartLevel = "CandleSpace"
HomeLevel = "CandleSpace"
TutorialStartLevel = "Dawn"
```

礼包标记让客户端认为教程/关卡已经完成，因此使用 `CandleSpace` 作为登录场景，直接进入遇境。关闭礼包后，新号通常会回到 `Dawn` 教程起点。

### 运营开关

后台入口：

```text
/admin/items
```

页面上的“开启新注册玩家一键满级白鸟套”对应 [items 路由](app.py) 中的 `new_player_bundle` 分支：

- 从物品、地图、收集品和 `unlock_preset.json` 重新生成配置表。
- 切换 `enabled`。
- 只影响之后新注册的玩家，不补发已有账号。

### 重要边界

- 这是 **Admin 直接写 SQLite 触发器**，不是官方 Repository API。
- 货币和魔法不在礼包触发器内；它们通过 Admin 的货币/魔法批量发放接口单独处理。
- 礼包只负责数据库数据；客户端动作菜单等级由 `new-player-emotes` 插件通过官方 `saveUserdataIfNewer` 修复。
- 不要手工 `UPDATE users` 模拟领取，否则会绕过触发器并造成数据不一致。

---

