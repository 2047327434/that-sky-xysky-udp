# Skyline Admin Console 2.7.0 发布说明

发布日期：2026-12-05

本版本为服务端栈新增 Docker 部署能力，覆盖 Admin 管理后台、QWD（Hermes 房间管理器）和 ColorSky Rust UDP 房间节点三个服务；同时把举报处理决策迁出主库、并精简了后台文案。XYSky 账号服务与 motd-proxy 继续使用宿主 systemd 部署。

## 重点更新

### Docker 三服务容器化

新增三个镜像，均由本仓库 CI 从源码构建：

| 服务 | 镜像 | 运行 | 端口 |
| --- | --- | --- | --- |
| Admin | `that-sky-xysky-udp-admin` | Python 3.12 + gunicorn | 8443/tcp |
| QWD | `that-sky-xysky-udp-qwd` | Node 22 + TypeScript | 1131/tcp+ws |
| ColorSky UDP | `that-sky-xysky-udp-colorsky` | Rust 1.85+ | 19133-19162/udp |

所有容器使用 `network_mode: host`，通过回环地址与宿主的 XYSky、motd-proxy 互通。

### Admin 容器

- 镜像 `WORKDIR /opt/xysky-admin`，与 app.py 内置默认路径一致，代码无需改动
- 通过挂载宿主 D-Bus socket 与 `/proc`、`/sys`，继续透传 `systemctl` 监控/管理宿主服务
- 数据卷与生产路径对齐，主库只读挂载
- 可选 TLS：检测到 `cert.pem` + `key.pem` 时自动启用 HTTPS

### QWD 容器

- 从 `that-sky-project/that-sky-xysky-udp-room-authority` 源码构建
- 内置默认 `config.yml`，`QWD_DEBUG_TOKEN` 环境变量可注入 `debug.api_token`

### ColorSky Rust UDP 容器

- 从 `that-sky-project/that-sky-colorsky-udp` 的 `qwd` 分支多阶段构建
- 单容器多进程：supervisord 托管 30 个房间进程，一个进程一个房间、最多 8 人
- 端口区间、QWD 地址、对外公网 IP 均由环境变量配置

## 编排与 CI

- `docker-compose.yml` 一键编排三服务
- `.env.docker.example` 提供环境变量模板
- `.github/workflows/docker.yml`：推送 `admin-console-v*` 标签或手动触发时，构建三镜像并推送到 GHCR（`latest` + 提交 SHA + Git 标签）

## 举报处理迁出主库

玩家举报的“已处理 / 已驳回”决策不再直写主库，改为写入独立状态库 `ADMIN_STATE_DB` 中的 `report_decisions` 表；举报封禁继续走官方 `infraction-create` API。

## 后台文案精简

后台页面文案去除了实现细节与官方 API 内部术语，改为面向运营的简洁表述。

## 升级步骤

```bash
cp .env.docker.example .env
# 编辑 .env，至少填写 PUBLIC_IP
vi .env

docker compose up -d --build
```

迁移前请先停止宿主上占用 `1131`、`8443`、`19133-19162` 端口的 systemd 单元，保留 `sky-xysky` 与 `xysky-motd-proxy`。

完整说明见 [docs/docker-zh.md](../docs/docker-zh.md)。

## 验证

```bash
docker compose ps
curl -s http://127.0.0.1:1131/healthz
ss -lunp | grep -E ':(19133|19138|19162)'
curl -sk -o /dev/null -w '%{http_code}\n' https://127.0.0.1:8443/admin/
```

## 回滚

Docker 是新增部署方式，原 systemd 配置仍在 `deploy/` 不受影响；`docker compose down` 后重新启用对应 systemd 单元即可。
