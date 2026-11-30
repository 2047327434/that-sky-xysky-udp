# Skyline Server

[中文](README_zh.md) · English

A modular, self-hosted server stack for **Sky: Children of the Light** private servers. This repository is a fork of [that-sky-project/that-sky-xysky-udp](https://github.com/that-sky-project/that-sky-xysky-udp) and adds a companion admin panel, HTTP/MOTD proxy, plugins, deployment examples, and documentation.

> **Unofficial project.** Not affiliated with, endorsed by, or sponsored by thatgamecompany. Sky: Children of the Light is a trademark of thatgamecompany. Use this software only where you have the legal right to do so. No game assets, player data, credentials, or proprietary binaries are included.

## Architecture

![Server architecture](docs/server-architecture.svg)

The stack is split into independent services:

| Component | Responsibility |
| --- | --- |
| `src/` | ENet/UDP real-time room server: join, level, movement, authority, QWD, and game message relay. |
| `admin/` | Flask/Gunicorn moderation and operations panel: players, reports, chat archive, rewards, seasons, monitoring. |
| `motd-proxy/` | HTTP/WebSocket reverse proxy: MOTD replacement, online-friend enhancement, account chat forwarding and archive. |
| `plugins/` | Optional server plugins: chat filtering, spam scoring, connection logging, wax multiplier. |
| `config/` | Example configuration for the account service and cache. |
| `deploy/` | systemd units and deployment notes. |
| `docs/` | Architecture and operational documentation. |

The account service (`sky-xysky`) is a separate, proprietary binary and is **not** included. The repository only contains the open UDP server and the companion services listed above.

## Features

- Complete UDP room lifecycle: join, level updates, movement, player transfer, authority election, disconnects.
- QWD room-authority integration and standalone mode.
- Admin panel with player management, moderation queues, reports, chat archive, mail, magic items, seasons, MOTD, wax yield, monitoring, and trends.
- Account chat archive with a 30-day retention policy and report-context views.
- MOTD/HTTP proxy with online-friend and friend-join handling.
- Prometheus metrics endpoint (optional).
- systemd hardening examples with minimal write paths.

## Requirements

- Node.js **>= 20** (Node.js 22 LTS recommended)
- Python **>= 3.10** (3.12 recommended for the admin panel)
- SQLite 3
- Linux with systemd (for the provided units)
- A compatible Sky client and your own game data

## Creating your fork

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

## Quick start

```bash
git clone https://github.com/YOUR_GITHUB_USERNAME/skyline-server.git
cd skyline-server

# UDP server
npm ci
cp config.example.yml config.yml
# Edit config.yml: public_uri, ports, QWD URL, metrics.
npm test
npm start

# Admin panel
cd admin
python3 -m venv venv
. venv/bin/activate
pip install -r requirements.txt
cp settings.example.json settings.json
# Generate PASSWORD_HASH and SECRET_KEY (see deploy/README.md), then edit settings.json.
python -m gunicorn --bind 127.0.0.1:8443 --workers 1 --threads 4 app:create_app()

# MOTD proxy (separate terminal)
cd ../motd-proxy
UPSTREAM_HOST=127.0.0.1 UPSTREAM_PORT=18080 LISTEN_PORT=8081 node proxy.js
```

For production, use the systemd units in `deploy/systemd/` and read `deploy/README.md`.

## Configuration

| File | Purpose |
| --- | --- |
| `config.example.yml` | UDP room server configuration. Copy to `config.yml`. |
| `debug.example.yml` | Packet/channel debug switches. Copy to `debug.yml` if needed. |
| `config/config.example.yml` | Account service configuration. Copy to `config/config.yml`. |
| `config/cache.example.yml` | Cache/Redis configuration. Copy to `config/cache.yml`. |
| `config/motd.example.json` | Login MOTD. Copy to your MOTD path. |
| `config/build_version.example.json` | Maintenance mode / build version. Copy to your data path. |
| `admin/settings.example.json` | Admin credentials and Flask secret. Copy to `settings.json`. |
| `admin/unlock_preset.example.json` | Minimal unlock preset example. Generate your own full preset. |
| `.env.example` | Environment variables used by the proxy and deployment. |

**Never commit real credentials.** `settings.json`, `.env`, TLS private keys, databases, logs, backups, and player data are ignored by `.gitignore`.

### Generating secrets

```bash
python -c "from werkzeug.security import generate_password_hash; print(generate_password_hash('change-me'))"
python -c "import secrets; print(secrets.token_hex(32))"
```

## Data and privacy

- The repository does **not** include `sky.db`, player data, chat archives, logs, backups, TLS private keys, or downloaded game assets.
- The admin chat archive stores only the fields needed for moderation and keeps them for at most 30 days.
- Session tokens are used only for validation and are not written to the archive or audit log.
- Do not paste production logs, player identifiers, or credentials into public issues.

## Security

Please read [SECURITY.md](SECURITY.md) before reporting a vulnerability. Do not open a public issue containing secrets, player data, or exploit details.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). By participating, you agree to the [Code of Conduct](CODE_OF_CONDUCT.md).

## License

This project is licensed under the **GNU Affero General Public License v3.0 (AGPL-3.0)**. See [LICENSE](LICENSE) and [NOTICE](NOTICE).

Because this is a fork of an AGPL-3.0 project, if you run a modified version as a network service, you must make the corresponding source code available to users of that service.

## Acknowledgements

- Upstream: [that-sky-project/that-sky-xysky-udp](https://github.com/that-sky-project/that-sky-xysky-udp)
- That Sky Project community
- All contributors to the open-source Sky server ecosystem
