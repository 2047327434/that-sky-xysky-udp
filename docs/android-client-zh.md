# Android 客户端接入自部署服务器

本文说明如何把已授权的官方 split APK 改为连接自部署服务器。内容原位于 README，现单独归档。

本节说明如何直接把**已授权的官方 split APK** 改成连接自部署服务器。方案不使用 hosts、DNS 劫持、root bind mount 或修改系统证书；只修改 ARM64 split 里的 `libBootloader.so` 原生域名引用，然后重新签署整套 split APK。

> 仅对你拥有或获授权测试的客户端和测试设备使用。修改后的安装包不再具有官方签名，可能失去 Google Play 更新、完整性校验或官方服务能力。不要把官方安装包或修改后的包公开分发。

### 适用范围

当前脚本只适用于：

```text
包名：com.tgc.sky.android
版本：0.35.6 (433304)
ABI：arm64-v8a
源文件：split_config.arm64_v8a.apk
源 SHA-256：51a779dc40918b9fae2c30cace96ea03ee6525324b234a22449445ea1365fb04
```

不同客户端版本的字符串槽和 ARM64 指令偏移不同。脚本会校验源文件 SHA-256；其他版本必须重新分析 `libBootloader.so`，不能直接复用偏移。

### 1. 准备工具和原始 split

需要：

- Python 3.8+
- Android SDK Build-Tools 中的 `apksigner`
- `adb`
- 原始官方 split APK 集合，至少包括 `base.apk`、`split_config.arm64_v8a.apk` 和该设备需要的资源 split
- 自己的签名 keystore

把整套 split 放到同一目录，不要只保留 `base.apk`：

```bash
mkdir -p build/splits build/signed
cp /path/to/official-splits/*.apk build/splits/
```

### 2. 修改 `libBootloader.so`

仓库提供 [tools/patch_android_bootloader.py](tools/patch_android_bootloader.py)。用法：

```bash
export HOST='https://sky.example'   # 换成你的公网 HTTP(S) 域名

python3 tools/patch_android_bootloader.py \
  --source build/splits/split_config.arm64_v8a.apk \
  --output build/splits/split_config.arm64_v8a.patched.apk \
  --host "$HOST"
```

脚本会：

1. 读取 split 中的 `lib/arm64-v8a/libBootloader.so`；
2. 替换官方账号/OTP/支持接口域名；
3. 修正引用这些字符串的 ARM64 `ADRP`/`ADD` 指令；
4. 保持 SO 大小和 ZIP 对齐，更新 ZIP CRC；
5. 生成同名 `.audit.json`，记录每个字符串和地址引用改动。

`--host` 必须带 `http://` 或 `https://`，不要带结尾斜杠，也不要填内部端口 `18080`。0.35.6 的保留槽位很短，`https://` 加域名总长度必须不超过 22 个字符；例如 `https://sky.example` 可以放进去，更长的域名需要使用更短的别名域名。

替换 patched split：

```bash
mv build/splits/split_config.arm64_v8a.apk \
   build/split_config.arm64_v8a.original.apk
cp build/splits/split_config.arm64_v8a.patched.apk \
   build/splits/split_config.arm64_v8a.apk
```

> 这个方案只修改 HTTP/HTTPS 入口。UDP 房间地址由服务端 `udp.uri` 下发，不在 APK 里写死；仍需保证服务端配置的公网 UDP 地址可达。

### 3. 重新签署全部 split

修改过任何一个 split 后，整套 split 必须使用同一个签名。先确认 keystore 和别名，再逐个签署：

```bash
export KS='release.keystore'
export KS_ALIAS='release'
export KS_PASS='keystore-password'
export KEY_PASS='key-password'

for apk in build/splits/*.apk; do
  name=$(basename "$apk")
  apksigner sign \
    --ks "$KS" \
    --ks-key-alias "$KS_ALIAS" \
    --ks-pass "pass:$KS_PASS" \
    --key-pass "pass:$KEY_PASS" \
    --out "build/signed/$name" \
    "$apk"
done

for apk in build/signed/*.apk; do
  apksigner verify --print-certs "$apk" >/dev/null || exit 1
done
```

如果 `base.apk` 原本带有官方签名，重新签署会改变整个应用的签名身份；Android 不会允许它覆盖安装官方版本。

### 4. 安装和验证

```bash
export DEVICE_SERIAL='你的设备序列号'
```

修改签名后必须先卸载官方版本；这会清空该应用的本地数据（服务器账号数据不受影响）：

```bash
adb -s "$DEVICE_SERIAL" uninstall com.tgc.sky.android || true
adb -s "$DEVICE_SERIAL" install-multiple -r build/signed/*.apk
adb -s "$DEVICE_SERIAL" shell dumpsys package com.tgc.sky.android \
  | grep -E 'versionName|versionCode'
```

启动后检查：

1. `https://你的域名` 使用 Android 信任的证书，不能是未安装 CA 的自签名证书；
2. 登录接口返回正常，不出现 502/504；
3. WebSocket 能连接并收到好友在线状态；
4. UDP 公网端口可达，能进入房间并看到其他玩家；
5. `adb logcat` 中没有持续的 TLS、WebSocket Upgrade 或 `libBootloader` 崩溃。

### 5. 回滚

回滚到官方包同样需要卸载修改版：

```bash
adb -s "$DEVICE_SERIAL" uninstall com.tgc.sky.android
adb -s "$DEVICE_SERIAL" install-multiple -r /path/to/official-splits/*.apk
```

### 常见错误

- **只改 `base.apk`**：当前客户端是 split APK 集合，缺少 ABI/资源 split 会无法启动或缺少地图。
- **只签一个 split**：所有 split 必须是同一签名，否则 `install-multiple` 失败。
- **域名太长**：0.35.6 的 native 字符串槽只有固定长度，超长会直接失败；换短域名。
- **把 UDP 地址填进 HTTP 域名**：HTTP/HTTPS 域名和 UDP `host:port` 是两套配置。
- **直接把官方 APK 公开分发**：修改包不具备官方签名，不应作为官方安装包传播。

---

