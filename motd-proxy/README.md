# MOTD / HTTP proxy

Node.js reverse proxy for account HTTP/WebSocket traffic.

## Responsibilities

- Replace the MOTD response.
- Serve client download files.
- Enhance online-friend responses.
- Forward friend-join responses.
- Forward account chat requests and archive successful messages through
  `archive-chat.py`.
- Optional packet-shape diagnostics (`CHAT_DEBUG=1`); diagnostics never print
  message bodies, player IDs, or tokens.

## Environment

| Variable | Default | Purpose |
| --- | --- | --- |
| `UPSTREAM_HOST` | `127.0.0.1` | Account service host. |
| `UPSTREAM_PORT` | `18080` | Account service port. |
| `LISTEN_HOST` | `127.0.0.1` | Proxy bind host. |
| `LISTEN_PORT` | `18081` | Proxy bind port. |
| `LEGACY_LISTEN_PORT` | `25565` | Legacy HTTP/WebSocket port. |
| `MOTD_FILE` | `/var/lib/xysky-motd/motd.json` | MOTD JSON. |
| `ONLINE_FRIENDS_SCRIPT` | `/opt/xysky/motd-proxy/online-friends.py` | Online-friend helper. |
| `CHAT_ARCHIVE_SCRIPT` | `/opt/xysky/motd-proxy/archive-chat.py` | Chat archive helper. |
| `DOWNLOAD_FILE` | example path | Client download file. |
| `WS_FIX_DOWNLOAD_FILE` | example path | WebSocket fix APK. |
| `CHAT_DEBUG` | unset | Set to `1` for redacted shape diagnostics. |

## Run

```bash
UPSTREAM_HOST=127.0.0.1 UPSTREAM_PORT=18080 LISTEN_PORT=8081 node proxy.js
```

## Chat archive

`archive-chat.py` writes to `player_chat_archive` in the configured SQLite
database. It requires write access to the database directory. The provided
systemd unit uses a drop-in to allow only `/opt/xysky/data/db`:

```ini
[Service]
ReadWritePaths=/opt/xysky/data/db
```

The archive keeps at most 30 days of account chat. Session tokens are not stored.

## Security

- Never log message bodies, player identifiers, session tokens, or signatures.
- Keep the proxy behind a trusted network.
- Use TLS for the admin panel and any public HTTP endpoint.
