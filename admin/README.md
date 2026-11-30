# Admin panel

Flask/Gunicorn operations panel for the Skyline server stack.

## Features

- Player lookup, currency, outfits, height/scale, progress, wings, sessions.
- Reports and social moderation.
- Player chat archive with time-range counts, timeline, and per-player filtering.
- Report detail shows the reported player's recent account chat, with the
  referenced message highlighted when the report contains a matching message ID.
- Mail, broadcast, magic items, seasons, MOTD, wax yield, monitoring, trends.
- Admin audit timeline.

## Setup

```bash
python3 -m venv venv
. venv/bin/activate
pip install -r requirements.txt

cp settings.example.json settings.json
python -c "from werkzeug.security import generate_password_hash; print(generate_password_hash('change-me'))"
python -c "import secrets; print(secrets.token_hex(32))"
# Put the hash and secret into settings.json.

python -m gunicorn --bind 127.0.0.1:8443 --workers 1 --threads 4 app:create_app()
```

For production, use the units in `../deploy/systemd/` and put the panel behind
TLS. Do not expose it directly to the public internet.

## Configuration

`settings.json` (untracked) supports:

| Key | Meaning |
| --- | --- |
| `ADMIN_USER` | Admin login name. |
| `PASSWORD_HASH` | Werkzeug password hash. |
| `SECRET_KEY` | Flask session signing secret. |
| `DATABASE` | SQLite database path. |
| `MOTD_FILE` | MOTD JSON path. |
| `WAX_YIELD_FILE` | Wax multiplier JSON path. |
| `BUILD_VERSION_FILE` | Maintenance mode JSON path. |
| `LOG_FILES` | Service log paths. |

See `app.py` for the full default configuration.

## Chat archive

- Table: `player_chat_archive`.
- Retention: 30 days, enforced on write and by the trends timer.
- Stored fields: message ID, sender, recipient, channel, level, message, timestamps.
- Session tokens are not stored.
- The archive covers account chat (`/account/chat/send`), not UDP in-game chat.

## Tests

```bash
python -m unittest test_app
```

Some tests skip when game data files are not present.
