# Docker 部署（中文）

本文说明如何用 Docker 部署 Skyline 的 **Admin 管理后台、QWD（Hermes 房间管理器）、ColorSky Rust UDP 房间节点** 三个服务。XYSky 账号服务与 motd-proxy 继续用宿主 systemd 部署。

> 仅支持 Linux（使用 `host network` 与 `pid: host`）。请仅在拥有合法授权的环境部署。

## 架构与边界

```text
XYSky(宿主 systemd) ──/allocate──▶ QWD(容器) ◀──WS── ColorSky(容器, 多进程) ──UDP──▶ 客户端
     ▲ 18080
Admin(容器) ──官方 bridge──▶ 127.0.0.1:18080
Admin(容器) ──监控/管理──▶ QWD 127.0.0.1:1131
```

| 服务 | 源码 | 运行 | 端口 |
| --- | --- | --- | --- |
| Admin | 本仓库 | Python 3.12 + gunicorn | 8443/tcp |
| QWD | `that-sky-project/that-sky-xysky-udp-room-authority` | Node 22 + TypeScript | 1131/tcp+ws |
| ColorSky UDP | `that-sky-project/that-sky-colorsky-udp@qwd` | Rust 1.85+ | 19133-19162/udp |

三个容器全部使用 `network_mode: host`，与宿主的 XYSky、motd-proxy 通过回环地址互通。

## 前置条件

- Linux 主机，已安装 Docker Engine 与 Compose v2
- 宿主上 XYSky 账号服务（`sky-xysky`）已在运行，桥接端口 `127.0.0.1:18080` 可达
- 已生成 Admin 认证配置（`settings.json`）；没有则参考 [deployment-zh.md](deployment-zh.md) 用 `scripts/bootstrap_settings.py` 生成
- 公网 IP 能承载 UDP 端口 `19133-19162`（云安全组放行）

## 快速开始

```bash
cp .env.docker.example .env
# 编辑 .env，至少填 PUBLIC_IP
vi .env

docker compose up -d --build
```

首次会从源码构建三个镜像（ColorSky 的 Rust 构建较慢，请耐心等待）。

## 从 systemd 迁移

迁移前先停止宿主上会占用相同端口的单元：

```bash
systemctl stop xysky-admin xysky-qwd
for p in $(seq 19133 19162); do
  [ "$p" = 19138 ] && u=xysky-udp-colorsky || u=xysky-udp-colorsky-$p
  systemctl stop "$u"
done
```

保留 `sky-xysky` 与 `xysky-motd-proxy` 在宿主运行。

## 各服务配置

### Admin

- 镜像默认 `WORKDIR /opt/xysky-admin`，与 app.py 内置路径一致，代码无需改动。
- 挂载的宿主路径（见 compose 的 `volumes`）：
  - `/opt/xysky/data`（只读：主库、客户端/服务端数据）
  - `/opt/xysky-admin/state`（读写：趋势 / 审计 / 聊天归档 / 举报决策）
  - `/opt/xysky-admin/settings.json`（只读：认证）
  - `/opt/xysky-admin/tls`（只读：可选 TLS 证书）
  - `/opt/xysky`（只读：日志）
- 容器通过挂载 `/run/dbus/system_bus_socket`、`/run/systemd/private` 透传宿主 systemd，使 Admin 仍能监控/重启宿主服务。`/proc`、`/sys` 挂载用于读取宿主 CPU/内存/负载。
- TLS：`docker/entrypoint.sh` 检测到 `cert.pem` + `key.pem` 时启用 HTTPS，否则纯 HTTP。

### QWD

- 使用镜像内置的默认 `docker/qwd/config.yml`；需要自定义时可在 compose 里覆盖挂载到 `/app/config.yml`。
- 设置 `.env` 的 `QWD_DEBUG_TOKEN` 会在启动时注入 `debug.api_token`；留空则调试接口不鉴权。

### ColorSky UDP

- 一个容器运行多个房间进程（supervisord），默认端口区间 `19133-19162`，一个进程一个房间、最多 8 人。
- 环境变量：
  - `PUBLIC_IP`（必填，客户端可达的公网 IP）
  - `QWD_URL`（默认 `ws://127.0.0.1:1131`）
  - `UDP_HOST`、`UDP_PORT_START`、`UDP_PORT_END`

## 构建与镜像

本地构建：

```bash
docker build -t skyline-admin .
docker build -t skyline-qwd docker/qwd
docker build -t skyline-colorsky docker/colorsky
```

CI（`.github/workflows/docker.yml`）在推送 `admin-console-v*` 标签或手动触发时，把三个镜像推送到 GHCR：

```text
ghcr.io/<owner>/that-sky-xysky-udp-admin
ghcr.io/<owner>/that-sky-xysky-udp-qwd
ghcr.io/<owner>/that-sky-xysky-udp-colorsky
```

标签：`latest`、提交 SHA、以及触发时的 Git 标签。

## 验证

```bash
docker compose ps

# QWD 健康与节点数
curl -s http://127.0.0.1:1131/healthz
curl -s http://127.0.0.1:1131/debug/allnode   # 若配置了 token，加 -H 'x-debug-token: <token>'

# UDP 监听
ss -lunp | grep -E ':(19133|19138|19162)'

# Admin 可访问
curl -sk -o /dev/null -w '%{http_code}\n' https://127.0.0.1:8443/admin/
```

预期：QWD `nodes` / `rooms` 数量等于端口区间长度，ColorSky 进程日志出现 `[QWD] connected`，客户端能加入房间并移动。

## 故障排查

- **Admin 无法透传 systemctl**：确认宿主有 `/run/dbus/system_bus_socket` 和 `/run/systemd/private`，且容器以 root 运行；`systemctl is-active sky-xysky` 应返回宿主结果。
- **QWD 起不来**：看 `docker compose logs qwd`；确认 1131 未被宿主占用。
- **ColorSky 注册不上**：确认 `QWD_URL` 是根地址（不带 `/allocate`）、`PUBLIC_IP` 正确、防火墙放行 UDP 端口；看 `docker compose logs colorsky` 是否反复重连。
- **客户端连不上**：优先检查云安全组 UDP 端口，以及 `public_uri` 是否与客户端实际可达地址一致。

## 回滚

Docker 是新增部署方式，原 systemd 配置仍在 `deploy/`，不受影响：

```bash
docker compose down
# 重新启用宿主 systemd 单元
systemctl start xysky-qwd xysky-admin
for p in $(seq 19133 19162); do
  [ "$p" = 19138 ] && u=xysky-udp-colorsky || u=xysky-udp-colorsky-$p
  systemctl start "$u"
done
```
