# Skyline Server

[中文](README.md) · English

> **Disclaimer**
>
> This project is an open-source server stack for **Sky: Children of the Light** private servers. It is not affiliated with, endorsed by, or sponsored by thatgamecompany. Sky: Children of the Light is a trademark of thatgamecompany.
>
> Use this software only where you have the legal right to do so. The repository does not include game assets, player data, credentials, TLS private keys, or proprietary binaries. Operators are responsible for compliance with applicable laws and game terms.
>
> This project is licensed under **AGPL-3.0**. If you run a modified version as a network service, you must make the corresponding source code available to its users.

---

## Contents

- [Overview](#overview)
- [Design principles](#design-principles)
- [Architecture](#architecture)
- [Admin panel](#admin-panel)
- [Repository layout](#repository-layout)
- [Requirements](#requirements)
- [Deployment](#deployment)
- [Configuration reference](#configuration-reference)
- [Operations](#operations)
- [Security](#security)
- [Observability](#observability)
- [Troubleshooting](#troubleshooting)
- [Fork workflow](#fork-workflow)
- [Contributing](#contributing)
- [License](#license)
- [Acknowledgements](#acknowledgements)

---

## Overview

Skyline Server is a modular, self-hosted server stack for **Sky: Children of the Light** private servers. It is a fork of [that-sky-project/that-sky-xysky-udp](https://github.com/that-sky-project/that-sky-xysky-udp) and packages the open UDP room server together with a companion administration panel, an HTTP/MOTD proxy, optional plugins, deployment units, and operational documentation.

The project is intended for operators who need a maintainable, auditable, and reproducible server deployment. It separates real-time networking, account-facing HTTP/WebSocket traffic, moderation, and operations into independent services so that each component can be deployed, monitored, and upgraded on its own schedule.

## Design principles

- **Separation of concerns.** Real-time UDP traffic, account HTTP/WebSocket traffic, moderation, and operations are isolated services.
- **Least privilege.** systemd units use `ProtectSystem=strict`, `ProtectHome=true`, and explicit write paths.
- **Data minimization.** The repository excludes databases, player data, chat archives, logs, backups, TLS private keys, and downloaded game assets.
- **Operational safety.** Configuration examples use placeholders; production secrets are supplied at deployment time and never committed.
- **Upstream compatibility.** The UDP server remains a fork of the upstream XYSky project and preserves its AGPL-3.0 licensing obligations.

## Architecture

![Server architecture](docs/server-architecture.svg)

| Component | Responsibility |
| --- | --- |
| `src/` | ENet/UDP real-time room server: join, level, movement, authority election, QWD integration, and game message relay. |
| `admin/` | Flask/Gunicorn administration panel: players, moderation, reports, chat archive, mail, magic items, seasons, MOTD, wax yield, monitoring, and trends. |
| `motd-proxy/` | HTTP/WebSocket reverse proxy: MOTD replacement, online-friend enhancement, friend-join handling, account chat forwarding, and chat archive. |
| `plugins/` | Optional account-service plugins: chat filtering, spam scoring, connection logging, and wax multiplier. |
| `config/` | Example configuration for the account service and cache. |
| `deploy/` | systemd units, drop-ins, and deployment notes. |
| `docs/` | Architecture and operational documentation. |

### Request flow

1. The game client connects to the UDP room server for real-time gameplay.
2. Account, social, and chat requests are routed through the HTTP/WebSocket proxy to the account service.
3. Successful account chat messages are archived by the proxy for moderation, subject to a 30-day retention policy.
4. The administration panel reads the shared SQLite database and performs controlled writes for moderation and operations.
5. The trends timer samples aggregate metrics and enforces retention for audit and chat archive data.

The account service (`sky-xysky`) is a separate proprietary binary and is **not** included. Operators must provide a compatible binary and their own game data.

---

## Admin panel

The Flask/Gunicorn panel provides authenticated operations, CSRF protection, controlled writes, and an audit timeline. Normal reads use a read-only SQLite connection; writes use short transactions.

### Capability matrix

| Module | Capabilities |
| --- | --- |
| Overview | User totals, online markers, database size, recent logins, service status, and maintenance mode. |
| User management | Search, pagination, online state, client version, level, login time, and currency summary. |
| Player profile | Currency, outfit, height/scale, wings, friends, devices, sessions, bans, progress stats, one-click unlock, and per-item progress editing. |
| Reports and penalties | State/type/offender filters, report detail, reported player's recent chat context, resolve/dismiss/login restriction. |
| Player messages | Retention total, time-range counts, sender filter, timeline pagination, message ID/channel/level. |
| Social moderation | Feed filters, author/keyword search, report/hide/like counts, hide/restore. |
| Mail and broadcast | Single/broadcast delivery, expiry, preview signature, audit records. |
| Magic items | Item catalog, quantity, single/broadcast delivery, notification mail. |
| Seasons and events | Event file selection, window editing, diff preview, restart after save. |
| Items and unlocks | Catalog search, outfit grants, new-player bundle initialization, unlock preset management. |
| MOTD/maintenance/wax | Login MOTD, maintenance mode, wax multiplier. |
| Monitoring and trends | Service status, ports, resources, logs, five-minute aggregate trends. |
| Audit | Admin change history by player, action type, and timeline. |

### Preview

> The screenshots below use sanitized mock data. They demonstrate the interface only and do not contain production player data.

<p align="center">
  <img src="docs/screenshots/dashboard.jpg" width="32%" alt="Dashboard">
  <img src="docs/screenshots/users.jpg" width="32%" alt="User management">
  <img src="docs/screenshots/reports.jpg" width="32%" alt="Reports">
</p>
<p align="center">
  <img src="docs/screenshots/chat-messages.jpg" width="32%" alt="Player messages">
  <img src="docs/screenshots/social.jpg" width="32%" alt="Social moderation">
  <img src="docs/screenshots/items.jpg" width="32%" alt="Items">
</p>

### Access and data boundaries

- The panel requires authentication, and every POST request validates CSRF.
- Reads use a read-only SQLite connection; writes use short transactions and are recorded in the audit timeline.
- Chat archive data is retained for at most 30 days; session tokens are not written to the archive or audit log.
- Restrict the panel to a trusted network and serve it over HTTPS in production.

---

## Repository layout

```text
.
├── src/                     # UDP room server (fork of XYSky UDP)
├── scripts/                 # Build, packaging, and smoke-test scripts
├── admin/                   # Flask/Gunicorn administration panel
├── motd-proxy/              # HTTP/WebSocket proxy and chat archive helper
├── plugins/                 # Optional account-service plugins
├── config/                  # Account service and cache examples
├── deploy/                  # systemd units and deployment guide
├── docs/                    # Architecture diagram and documentation
├── config.example.yml       # UDP server example configuration
├── debug.example.yml        # Packet/channel debug switches
├── package.json             # Node.js dependencies and scripts
└── README.md
```

## Requirements

| Component | Requirement |
| --- | --- |
| Operating system | Linux with systemd (recommended for production) |
| Node.js | >= 20; Node.js 22 LTS recommended |
| Python | >= 3.10; Python 3.12 recommended for the admin panel |
| Database | SQLite 3 |
| Reverse proxy | Optional, for TLS termination and hostname routing |
| Game data | Your own compatible client data and account service binary |

## Deployment

Two deployment paths are supported:

- **systemd deployment (recommended for production).** Uses the provided units, drop-ins, and explicit write paths.
- **Manual deployment (development and small installations).** Runs each service in a terminal or process supervisor.

Container images are not published by this repository. If you containerize the stack, build and pin your own images and preserve the same filesystem and secret boundaries described below.

### Option A: systemd deployment (recommended)

#### 1. Prepare the host

Create a dedicated service account where possible, and prepare the directory layout:

```bash
sudo useradd --system --home /opt/xysky --shell /usr/sbin/nologin skyline || true
sudo mkdir -p /opt/xysky /opt/xysky-admin /opt/xysky/data/db
sudo mkdir -p /opt/xysky/data/events /opt/xysky/data/server /var/lib/xysky-motd
sudo chown -R skyline:skyline /opt/xysky /opt/xysky-admin /var/lib/xysky-motd
```

The example units use `root` for compatibility with the existing deployment. For production, prefer a dedicated user and adjust `User=`, `Group=`, and file ownership accordingly.

#### 2. Install runtimes

Install Node.js 20+ and Python 3.10+ from your distribution or a trusted runtime manager. Verify:

```bash
node --version
npm --version
python3 --version
```

#### 3. Deploy the source

```bash
sudo -u skyline git clone https://github.com/YOUR_GITHUB_USERNAME/skyline-server.git /opt/xysky
cd /opt/xysky

npm ci
```

For the admin panel:

```bash
cd /opt/xysky-admin
sudo -u skyline python3 -m venv venv
sudo -u skyline ./venv/bin/pip install -r /opt/xysky/admin/requirements.txt
```

#### 4. Configure the UDP server

```bash
cd /opt/xysky
sudo -u skyline cp config.example.yml config.yml
sudo -u skyline cp debug.example.yml debug.yml   # optional
```

Edit `config.yml` and set at minimum:

- `room.host` and `room.port`
- `room.public_uri` (the address clients can reach)
- `qwd.url` if using a room authority; leave empty for standalone mode
- `metrics.enabled`, `metrics.host`, and `metrics.port` if Prometheus scraping is required

Validate the configuration:

```bash
npm test
```

#### 5. Configure the account service

The account service is proprietary and is not included. Provide a compatible binary at the path referenced by `deploy/systemd/sky-xysky.service`, or adjust `ExecStart`.

```bash
cd /opt/xysky
sudo -u skyline cp config/config.example.yml config/config.yml
sudo -u skyline cp config/cache.example.yml config/cache.yml
```

Set the database path, JWT secret, database credentials, Redis password, CDN key, MQTT password, and moderation token in `config/config.yml` and `config/cache.yml`. Generate secrets with the commands in [Generating secrets](#generating-secrets).

#### 6. Configure the admin panel

```bash
cd /opt/xysky-admin
sudo -u skyline cp settings.example.json settings.json
sudo -u skyline chmod 600 settings.json
```

Generate a password hash and a Flask secret:

```bash
python3 -c "from werkzeug.security import generate_password_hash; print(generate_password_hash('change-me'))"
python3 -c "import secrets; print(secrets.token_hex(32))"
```

Place the values into `settings.json`:

```json
{
  "ADMIN_USER": "admin",
  "PASSWORD_HASH": "REPLACE_WITH_WERKZEUG_PASSWORD_HASH",
  "SECRET_KEY": "REPLACE_WITH_RANDOM_SECRET"
}
```

Provide TLS certificates for the admin panel at the paths referenced by `deploy/systemd/xysky-admin.service`, or terminate TLS at a reverse proxy and bind Gunicorn to loopback.

#### 7. Configure the MOTD proxy

The proxy reads its upstream and listen settings from environment variables. The provided unit uses:

```ini
Environment=UPSTREAM_HOST=127.0.0.1
Environment=UPSTREAM_PORT=18080
Environment=LISTEN_HOST=0.0.0.0
Environment=LISTEN_PORT=80
```

Set `MOTD_FILE`, `ONLINE_FRIENDS_SCRIPT`, `CHAT_ARCHIVE_SCRIPT`, `DOWNLOAD_FILE`, and `WS_FIX_DOWNLOAD_FILE` as needed. The chat archive helper requires write access to the database directory; the provided drop-in allows only `/opt/xysky/data/db`.

#### 8. Install systemd units

```bash
sudo cp deploy/systemd/*.service /etc/systemd/system/
sudo cp deploy/systemd/*.timer /etc/systemd/system/
sudo mkdir -p /etc/systemd/system/xysky-admin.service.d
sudo cp deploy/systemd/xysky-admin.service.d/*.conf /etc/systemd/system/xysky-admin.service.d/
sudo mkdir -p /etc/systemd/system/xysky-motd-proxy.service.d
sudo cp deploy/systemd/xysky-motd-proxy.service.d/*.conf /etc/systemd/system/xysky-motd-proxy.service.d/
sudo systemctl daemon-reload
```

#### 9. Start services in order

```bash
sudo systemctl enable --now sky-xysky.service
sudo systemctl enable --now sky-xysky-udp.service
sudo systemctl enable --now xysky-motd-proxy.service
sudo systemctl enable --now xysky-admin.service
sudo systemctl enable --now xysky-admin-trends.timer
```

Verify:

```bash
systemctl is-active sky-xysky sky-xysky-udp xysky-motd-proxy xysky-admin xysky-admin-trends.timer
systemctl status xysky-motd-proxy --no-pager
journalctl -u xysky-motd-proxy -n 100 --no-pager
```

#### 10. TLS and reverse proxy

Terminate TLS at a trusted reverse proxy or load balancer. Recommended controls:

- Admin panel: HTTPS only, restricted to a trusted network or VPN.
- HTTP/WebSocket proxy: TLS termination, request size limits, and rate limiting.
- UDP server: expose only the ENet port; do not expose the database or admin port publicly.
- Set secure cookies, HSTS, and a strict Content Security Policy at the edge.

#### 11. Firewall

Allow only the ports required by your deployment. Typical examples:

| Port | Protocol | Purpose |
| --- | --- | --- |
| 80 | TCP | HTTP proxy / redirect |
| 443 | TCP | TLS termination |
| 8443 | TCP | Admin panel (restrict to trusted networks) |
| 19132 | UDP | UDP room server (example) |
| 25565 | TCP | Legacy HTTP/WebSocket proxy (if used) |
| 9100 | TCP | Prometheus metrics (loopback or trusted network only) |

### Option B: manual deployment

Use this path for development or small installations.

```bash
git clone https://github.com/YOUR_GITHUB_USERNAME/skyline-server.git
cd skyline-server

# UDP server
npm ci
cp config.example.yml config.yml
npm test
npm start

# Admin panel
cd admin
python3 -m venv venv
. venv/bin/activate
pip install -r requirements.txt
cp settings.example.json settings.json
# Generate PASSWORD_HASH and SECRET_KEY, then edit settings.json.
python -m gunicorn --bind 127.0.0.1:8443 --workers 1 --threads 4 app:create_app()

# MOTD proxy (separate terminal)
cd ../motd-proxy
UPSTREAM_HOST=127.0.0.1 UPSTREAM_PORT=18080 LISTEN_PORT=8081 node proxy.js
```

## Configuration reference

| File | Purpose |
| --- | --- |
| `config.example.yml` | UDP room server configuration. Copy to `config.yml`. |
| `debug.example.yml` | Packet and channel debug switches. Copy to `debug.yml` if needed. |
| `config/config.example.yml` | Account service configuration. Copy to `config/config.yml`. |
| `config/cache.example.yml` | Cache and Redis configuration. Copy to `config/cache.yml`. |
| `config/motd.example.json` | Login MOTD. Copy to your MOTD path. |
| `config/build_version.example.json` | Maintenance mode and build version. Copy to your data path. |
| `admin/settings.example.json` | Admin credentials and Flask secret. Copy to `settings.json`. |
| `admin/unlock_preset.example.json` | Minimal unlock preset example. Generate your own full preset. |
| `.env.example` | Environment variables used by the proxy and deployment. |

### Generating secrets

```bash
python3 -c "from werkzeug.security import generate_password_hash; print(generate_password_hash('change-me'))"
python3 -c "import secrets; print(secrets.token_hex(32))"
```

### Database initialization

The admin panel creates its auxiliary tables on startup, including:

- `player_chat_archive` for moderation-relevant account chat
- `admin_audit_events` for administrative audit history
- `admin_metric_samples` for aggregate trends

The account service owns the remaining schema. Ensure the database directory is writable by the services that need it, and back up the database before upgrades.

### Retention

- Chat archive: at most 30 days, enforced on write and by the trends timer.
- Admin audit events: 30 days.
- Metric samples: 90 days.

## Operations

### Service management

```bash
systemctl status xysky-motd-proxy --no-pager
systemctl restart xysky-motd-proxy
journalctl -u xysky-motd-proxy -f
```

### Health checks

- `systemctl is-active` for every unit.
- Proxy logs should show a listening message and no repeated upstream failures.
- Admin panel should return HTTP 200 over HTTPS.
- UDP server logs should show a bound ENet endpoint.
- Chat archive should grow only for successful account chat requests.

### Backup

```bash
sudo systemctl stop xysky-motd-proxy xysky-admin
sudo sqlite3 /opt/xysky/data/db/sky.db ".backup '/var/backups/sky-$(date +%F).db'"
sudo systemctl start xysky-admin xysky-motd-proxy
```

Back up configuration files, TLS material, and the database together. Store backups outside the repository and restrict access.

### Upgrade

```bash
cd /opt/xysky
sudo -u skyline git pull --ff-only
sudo -u skyline npm ci
cd /opt/xysky-admin
sudo -u skyline ./venv/bin/pip install -r /opt/xysky/admin/requirements.txt
sudo systemctl restart sky-xysky-udp xysky-motd-proxy xysky-admin
sudo systemctl restart xysky-admin-trends.timer
```

Run the test suites before restarting production services.

### Rollback

1. Stop the affected services.
2. Restore the previous source revision and configuration.
3. Restore the database backup if a schema migration was applied.
4. Run `systemctl daemon-reload` if units changed.
5. Restart services and verify health checks.

## Security

- Never commit `settings.json`, `.env`, TLS private keys, databases, logs, backups, or player data.
- Run services with the least privilege required and keep `ProtectSystem=strict`.
- Restrict the admin panel to a trusted network and enforce HTTPS.
- Rotate secrets after any suspected exposure.
- Review the AGPL-3.0 obligations before operating a modified public service.
- Report vulnerabilities privately according to [SECURITY.md](SECURITY.md).

## Observability

- Enable the optional Prometheus endpoint in `config.yml` and scrape it from a trusted network.
- Use structured logs and centralized log retention.
- Monitor service restarts, upstream failures, database size, chat archive growth, and admin audit events.
- The trends timer writes aggregate samples every five minutes.

## Troubleshooting

| Symptom | Likely cause | Resolution |
| --- | --- | --- |
| `attempt to write a readonly database` | systemd sandbox does not allow the database path | Add the database directory to `ReadWritePaths` in the relevant drop-in. |
| `EADDRINUSE` | Port conflict | Change the configured port or stop the conflicting service. |
| Admin panel returns 503 | Database path, permissions, or schema issue | Check `journalctl -u xysky-admin`, database ownership, and migrations. |
| Proxy returns 502 | Account service is down or unreachable | Check `sky-xysky.service` and `UPSTREAM_HOST`/`UPSTREAM_PORT`. |
| Chat archive stays empty | Request did not reach `/account/chat/send`, or database write failed | Check proxy logs, upstream status, and database permissions. |
| Node.js syntax or runtime error | Unsupported Node.js version | Use Node.js 20+; Node.js 22 LTS is recommended. |

## Fork workflow

This repository is a sanitized snapshot. To publish it as a GitHub fork while preserving upstream history:

1. Fork [that-sky-project/that-sky-xysky-udp](https://github.com/that-sky-project/that-sky-xysky-udp) on GitHub.
2. Clone your fork:
   ```bash
   git clone https://github.com/YOUR_GITHUB_USERNAME/that-sky-xysky-udp.git
   cd that-sky-xysky-udp
   ```
3. Copy this sanitized tree over the clone without replacing `.git`:
   ```bash
   tar -C /path/to/skyline-server-opensource/repo --exclude=.git -cf - . | tar -xf -
   ```
4. Review, commit, and push:
   ```bash
   git add .
   git commit -m "feat: open-source Skyline server stack"
   git push origin main
   ```

Do not push real credentials, player data, databases, logs, backups, TLS private keys, game assets, or the proprietary account service binary.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). By participating, you agree to the [Code of Conduct](CODE_OF_CONDUCT.md).

## License

This project is licensed under the **GNU Affero General Public License v3.0 (AGPL-3.0)**. See [LICENSE](LICENSE) and [NOTICE](NOTICE).

Because this is a fork of an AGPL-3.0 project, if you run a modified version as a network service, you must make the corresponding source code available to users of that service.

## Acknowledgements

- Upstream: [that-sky-project/that-sky-xysky-udp](https://github.com/that-sky-project/that-sky-xysky-udp)
- That Sky Project community
- All contributors to the open-source Sky server ecosystem
