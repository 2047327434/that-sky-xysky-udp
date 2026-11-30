# Architecture

This document describes the logical architecture. It intentionally omits real
addresses, credentials, tokens, and player data. See
[server-architecture.svg](server-architecture.svg) for the diagram.

## Components

```mermaid
flowchart TB
  Client[Sky client]
  Admin[Admin browser]

  Proxy[motd-proxy<br/>HTTP/WebSocket]
  Account[sky-xysky<br/>account service]
  UDP[xysky-udp<br/>ENet room server]
  AdminPanel[xysky-admin<br/>Flask/Gunicorn]
  QWD[QWD room authority]
  Archive[archive-chat.py]
  Timer[trends timer]
  DB[(SQLite sky.db)]
  Files[Config / MOTD / backups]

  Client -->|HTTP/WS| Proxy
  Client -->|ENet/UDP| UDP
  Admin -->|HTTPS| AdminPanel

  Proxy -->|HTTP| Account
  Proxy -->|successful chat| Archive
  Archive --> DB

  AdminPanel -->|read / controlled write| DB
  AdminPanel --> Files

  UDP -->|room allocation / migration| QWD
  UDP -->|runtime state| DB

  Timer -->|aggregate samples / retention| DB
  Timer --> Files
```

## Responsibilities

### `xysky-udp` (`src/`)

- ENet transport and packet codec.
- Join, level, movement, authority election, disconnect, and player lifecycle.
- Game message relay, including player state, level data, and music sync.
- QWD integration for room allocation, migration, and telemetry.
- Optional Prometheus metrics listener.

### `motd-proxy`

- Reverse proxy for account HTTP/WebSocket traffic.
- MOTD replacement and client download endpoints.
- Online-friend enhancement and friend-join handling.
- Forwards account chat requests and archives successful messages through
  `archive-chat.py`.
- Does not persist session tokens.

### `xysky-admin`

- Flask/Gunicorn admin panel.
- Player lookup, currency, outfits, height/scale, progress, wings, sessions.
- Reports and social moderation.
- Player chat archive views and report context.
- Mail, broadcast, magic items, seasons, MOTD, wax yield.
- Monitoring, trends, logs, and admin audit timeline.
- Uses a read-only SQLite connection for normal reads and short-lived write
  connections for controlled actions.

### `plugins`

- Optional server hooks loaded by the account service.
- Chat filtering, spam scoring, connection logging, wax multiplier.

### Data and scheduled jobs

- `sky.db` is the shared business database.
- `player_chat_archive` stores moderation-relevant account chat for at most 30 days.
- `admin_audit_events` and `admin_metric_samples` support operations and trends.
- The trends timer runs every five minutes and also enforces retention.

## Trust boundaries

- The account service is the authentication authority. The proxy and admin panel
  must not trust client-supplied identity fields without server-side validation.
- The admin panel must be reachable only over HTTPS from a trusted network.
- The UDP server exposes only the room protocol; it does not handle account chat
  archive storage.
- Secrets belong in untracked configuration (`settings.json`, `.env`, TLS keys),
  never in source control.

## Not included

- The proprietary `sky-xysky` account service binary.
- Game client assets and extracted game data.
- Player databases, chat archives, logs, backups, and TLS private keys.
