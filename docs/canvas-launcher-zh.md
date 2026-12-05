# Canvas Skyline 登录壳构建说明

本目录不复制 Canvas 上游源码。GitHub Actions 在构建时固定拉取：

```text
https://github.com/skyprotocol/Canvas-Open-Source
commit d9a53c2
```

然后运行：

```text
tools/patch-canvas-launcher.py
```

## 打补丁的内容

| 文件 | 改动 |
| --- | --- |
| `com/tgc/sky/BuildConfig.java` | `SKY_SERVER_HOSTNAME` 改为 `yuhanghome.icu` |
| `auth/WebLogin.java` | OAuth 地址从 `/account/auth/oauth_*` 改为 `/launcher/oauth_*` |
| `auth/Twitch.java` | 使用 `type: Launcher`，底层枚举仍使用客户端已有的 `Twitch` 类型 |

Canvas 自己的 `WebLogin` 已经具备真正登录所需的流程：

1. 打开 `/launcher/oauth_signin`
2. 拦截 `/launcher/oauth_redirect`
3. HTTP 拉取回调 JSON
4. 读取 `id`、`token`、`alias`
5. 调 `submitSignInState`，把账号状态交给游戏原生层
6. 后续客户端向 `/account/auth/login` 发送 `type: Twitch` + `key: token`
7. 服务端 `launcher-auth.js` 校验令牌并返回官方登录结构

## 构建

GitHub Actions：

```text
Actions → canvas-launcher → Run workflow
```

产物：

```text
canvas-skyline-debug/*.apk
```

这个构建依赖 Canvas 上游的游戏 native 适配与客户端资源。仓库本身不包含官方游戏 native 库；如果上游工程没有匹配的游戏库，构建出来的 APK 只能作为壳/加载器，不能独立运行游戏。

## 当前限制

- Canvas 的上游仓库没有公开 LICENSE；本项目只在 CI 构建时引用固定 commit，不把上游源码复制进本仓库，也不重新分发上游源码。
- Canvas 依赖特定版本的游戏 native 库和 ABI（当前源码配置为 arm64-v8a）。客户端版本变化后要重新核对 `BuildConfig.VERSION_CODE`、native 库和 hook 点。
- 未提供游戏 APK/native 库时，只能验证 Java 层补丁和 CI 编译，不能在容器里完成真实游戏启动验证。
- 服务器端启动器账号、`launcher-auth.js` 与 Canvas 壳必须使用同一台服务器和同一套 `/launcher/*` 契约。
