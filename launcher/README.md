# Skyline 启动器（Android）

一个最小可用的启动器：登录启动器账号、保存会话、启动已安装的 Sky 客户端，并把账号信息作为 Intent 附加参数传过去。

## 能力

| 功能 | 说明 |
| --- | --- |
| 启动器账号登录 | 调 `https://<服务器>/launcher/oauth_signin`，自动取 nonce、提交账号密码、按 302 跟随拿到 JSON |
| 多账号保存 | 按「服务器 + 账号」去重保存到 SharedPreferences，令牌 7 天有效 |
| 账号选择 | 列表点选后启动、复制令牌或删除 |
| 启动客户端 | 按包名查询已安装客户端，显示版本与签名摘要，`startActivity` 启动 |
| 传参 | Intent 附加 `skyline.server` / `skyline.token` / `skyline.user_id` / `skyline.alias` |

## 重要限制

**官方 Sky 客户端不会读取这些 Intent 参数**，所以「拉起 + 绑定指定账号」只在配套客户端壳里成立。本启动器负责登录、选号、启动与传参；真正让客户端使用该会话，需要壳侧按 `docs/launcher-zh.md` 改造（登录地址、`type: Twitch`、解析 `{id, token, alias}`）。

## 构建

本仓库的 GitHub Actions 会构建调试包：

```text
Actions → launcher → 运行结束后下载 sky-launcher-debug 工件
```

本地构建（需要 Android SDK 与 JDK 17）：

```bash
cd launcher
gradle assembleDebug
# 输出：app/build/outputs/apk/debug/app-debug.apk
```

## 使用

1. 后台「玩家中心 → 启动器账号」发放账号，绑定到玩家
2. 打开 App，填服务器域名（默认 `yuhanghome.icu`）、启动器账号、密码，点「登录并保存账号」
3. 在列表里点选账号
4. 客户端包名默认 `com.tgc.sky.android`，可改
5. 点「启动游戏」

## 包名与签名

- 默认查询 `com.tgc.sky.android`，`AndroidManifest.xml` 的 `<queries>` 里已声明官方与常见渠道包名
- 启动前会读 `PackageInfo`，在状态栏显示版本号与签名 SHA-256 前缀，便于确认拉起的是哪个客户端
- 若你的客户端包名不同，直接在输入框里改

## 安全

- 令牌存在 App 私有 SharedPreferences
- 不保存账号密码，密码只用于一次登录
- 令牌可随时在后台删除账号或调用 `session-delete` 使其失效
