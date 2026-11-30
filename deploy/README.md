# Deployment

Example systemd units for a single-host deployment. Adjust paths, users, and
ports to your environment.

## Layout

The units assume:

| Path | Purpose |
| --- | --- |
| `/opt/xysky` | Account service and UDP server. |
| `/opt/xysky/xysky-udp` | UDP server source. |
| `/opt/xysky/motd-proxy` | MOTD/HTTP proxy. |
| `/opt/xysky-admin` | Admin panel. |
| `/opt/xysky/data/db` | SQLite database directory. |
| `/opt/xysky/data/events` | Season/event configuration. |
| `/opt/xysky/data/server` | Server configuration and MOTD. |
| `/var/lib/xysky-motd` | MOTD state directory. |

The proprietary account service binary (`/opt/xysky/xysky-linux-x64`) and game
data are **not** included. Provide your own compatible binary and data.

## Install

```bash
sudo mkdir -p /opt/xysky /opt/xysky-admin
# Copy the repository contents to the paths above.

# UDP server
cd /opt/xysky
npm ci
cp config.example.yml config.yml
# Edit config.yml.

# Admin panel
cd /opt/xysky-admin
python3 -m venv venv
. venv/bin/activate
pip install -r requirements.txt
cp settings.example.json settings.json
# Edit settings.json.

# MOTD proxy
cd /opt/xysky/motd-proxy
# Configure environment in the unit or an EnvironmentFile.
```

## Generate secrets

```bash
python -c "from werkzeug.security import generate_password_hash; print(generate_password_hash('change-me'))"
python -c "import secrets; print(secrets.token_hex(32))"
```

Put the hash and secret into `settings.json`. Never commit them.

## systemd

```bash
sudo cp deploy/systemd/*.service /etc/systemd/system/
sudo cp deploy/systemd/*.timer /etc/systemd/system/
sudo mkdir -p /etc/systemd/system/xysky-admin.service.d
sudo cp deploy/systemd/xysky-admin.service.d/*.conf /etc/systemd/system/xysky-admin.service.d/
sudo mkdir -p /etc/systemd/system/xysky-motd-proxy.service.d
sudo cp deploy/systemd/xysky-motd-proxy.service.d/*.conf /etc/systemd/system/xysky-motd-proxy.service.d/
sudo systemctl daemon-reload
sudo systemctl enable --now sky-xysky-udp.service
sudo systemctl enable --now xysky-motd-proxy.service
sudo systemctl enable --now xysky-admin.service
sudo systemctl enable --now xysky-admin-trends.timer
```

`sky-xysky.service` is provided as an example for the proprietary account
service. It will not start without the binary.

## Hardening

- `ProtectSystem=strict` and `ProtectHome=true` are enabled.
- Only the database directory is writable by the proxy and trends timer.
- The admin panel is bound to HTTPS and should be reachable only from a trusted
  network.
- Keep TLS private keys outside the repository.
- Do not log message bodies, player identifiers, tokens, or credentials.

## Backups

Back up `sky.db` and configuration files before upgrades. The admin panel and
deployment scripts create backups under untracked directories; never commit them.

## Rollback

1. Stop the affected service.
2. Restore the previous binary/source and configuration.
3. Restore the database backup if a migration changed the schema.
4. `systemctl daemon-reload` and restart.
5. Verify health and logs.
