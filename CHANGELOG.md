# Changelog

All notable changes to Skyline Admin Console are documented here. The format follows Keep a Changelog and the project uses Semantic Versioning.

## [Unreleased]

### Added

- `chat-commands` v1.8.3 currency claim commands: `/指令 货币`, `/指令 货币 <货币名>` and `/指令 货币 <货币名> <数量>`, with a concise help menu that explicitly lists the season-candle format, `/指令 货币 全部` full list and a 99,999 balance cap. `季节蜡烛`, `奇妙之旅限定蜡烛` and `season_candle` resolve to the same currency.
- Currency claims push the official `inbox_attachment.update_currency` WebSocket message after the repository write, so online clients update immediately without changing any WS interface.
- `admin-bridge` maintenance action `currency-zero-all` for zeroing every currency field through the official repository.

### Fixed

- Trend samples now read the online count from the official `online` bridge action instead of SQLite `player_status`; failed official reads skip the sample rather than writing a misleading zero.

## [2.1.1] - 2026-12-04

### Added

- Chinese deployment runbook in `docs/deployment-zh.md`, covering Admin, bridge, plugins, systemd, Nginx, verification and rollback.
- Consistent SQLite backups through the Python Backup API, with a six-hour systemd timer and 14-file retention.
- Daily `quick_check` monitoring and weekly full `integrity_check`/`foreign_key_check` timers.
- Plugin README guidance for the one-command `plugins/install.sh` installer.

### Changed

- README now documents the new-player bundle implementation, the standalone plugin directory and the database hardening workflow.
- Repository version marker updated to `2.1.1`.

## [2.1.0] - 2026-12-04

### Added

- Visual daily quest editor with selectable difficulty and multi-select quest lists for today and tomorrow.
- Searchable player pickers, quest pickers and progress input in task administration forms.
- Natural Beijing time picker for event preview; the backend converts it to the official millisecond timestamp.
- Complete production Admin source, templates, static assets, tests, trend sampler and unlock preset in the repository.
- All self-hosted XYSky plugins, including `admin-bridge`, `chat-commands`, `new-player-emotes`, `collectible-level-12`, wax yield, MOTD, chat filter, spam scoring/blocking and connection logging.
- Plugin inventory and operational notes in `plugins/README.md`.
- One-command plugin installer in `plugins/install.sh` with backups and service restart.
- Consistent SQLite backup via the Python Backup API, with six-hour systemd timer and 14-file retention.
- Daily `quick_check` and weekly full `integrity_check`/`foreign_key_check` systemd timers.
- README section documenting the new-player bundle tables, SQLite triggers, whitebird outfit, random permanent wing and the direct-to-Home data path.
- Full Chinese deployment runbook in `docs/deployment-zh.md`.
- Dedicated Admin Bridge guide in `docs/bridge.md` with installation, authentication, action examples, extension steps and troubleshooting.
- Chinese release notes in `docs/release-2.1.0-zh.md`.

### Changed

- Admin read connections now open the SQLite file with `mode=rw` plus `PRAGMA query_only=ON`, allowing SQLite to maintain WAL shared memory while still rejecting business writes.
- Admin player height, scale, outfit, wing, currency, friend, ban/unban and single-mail actions now call the official bridge instead of writing the XYSky SQLite database directly.
- `admin-bridge` height/outfit writes use the official JSON-string contract and no longer fall back to direct SQLite writes.
- Added official `collectible-set` and `wing-set` bridge actions.
- The new-player bundle trigger is rebuilt on application startup so updated trigger definitions take effect.
- New players receive one additional random permanent wing (`s_xxxx`).
- Quest updates can set progress without requiring a raw user-data JSON payload.
- Event preview accepts an operator-friendly local date/time instead of a raw epoch value.
- Admin retains `.env` path, bridge host/port and session configuration while matching the production feature set.

### Fixed

- Daily quest administration no longer requires editing raw configuration JSON for common changes.
- Task progress player lookup no longer requires manually pasting a UUID.
- Event preview no longer requires manually calculating milliseconds.
- New-player emote repair retries after connect and disconnect to handle late userdata writes.

### Security

- Bridge documentation explicitly covers loopback-only deployment, shared-secret handling, audit logging, batch limits and the absence of plugin sandboxing.
- Repository ignores production settings, bridge secrets, TLS material, databases, logs, backups and runtime state.

## [2.0.0] - 2026-12-04

### Added

- Independent Flask administration console with grouped navigation for players, tasks and events, social moderation, messages, notifications and platform operations.
- Live overview dashboard with KPI cards, host metrics, recent players, quick actions and service status.
- Player management for search, profiles, online state, height presets, body scale, currency, items, consumables, buffs, saves, outfits, wings, devices and sessions.
- Season scheduling board with active, upcoming, scheduled and unplaced states.
- Season editor with start/end time presets, task collection switching, shop event alignment and YAML diff preview.
- Event reload workflow that verifies the loaded event document and falls back to an account service restart when verification fails.
- Social moderation for friends, feeds, comments, official chat records, player reports, social reports and infractions.
- Single-player messages, global mail, delivery status, MOTD management, WebSocket notifications and broadcasts.
- Service monitoring, trend sampling, plugin management, maintenance mode, build version and wax multiplier controls.
- `admin-bridge` v2.0.0 plugin with action-based access to XYSky repositories, static data, daily quests, event engine, messages, currency, consumables and WebSocket APIs.
- Shared-secret bridge authentication with constant-time comparison and write-action audit logging.
- Static data revision fingerprints, atomic writes and automatic backups.
- Batch currency and spell grants with pagination, memory guard and per-item failure details.
- Bootstrap script for administrator password hash and Flask session key.
- Bootstrap script for the bridge shared secret.
- systemd and Nginx deployment templates.
- Architecture, API, security, contribution and changelog documentation.

### Changed

- Season saves now prefer hot reload over account service restart.
- Overview and monitor pages poll live data without full-page reloads.
- Height and body editing use selectable presets instead of free-form numeric input.
- Legacy season routes redirect to the task and event navigation structure.
- Official bridge calls are isolated behind `OfficialClient` and configurable host/port settings.
- Runtime paths, bridge endpoint and session settings are configurable through environment variables.
- Admin configuration is loaded from an external `settings.json` outside the repository.

### Fixed

- Monitor requests were blocked by a Content-Security-Policy that lacked `connect-src`.
- Monitor error counts included warnings and duplicated file/journal entries.
- Overview could briefly show placeholder values before the first polling cycle.
- Season schedule ordering placed the oldest ended season first.
- Season preview lacked an operator-readable summary before the YAML diff.
- Hot reload state could leave a stale “configuration not loaded” warning after a verified reload.
- Static data and season writes now create backups before replacing files.
- Message delivery uses request IDs to avoid duplicate sends.

### Security

- Removed production credentials, password hashes, session keys, TLS material, databases, logs and player data from the distribution.
- Added `.gitignore` rules for settings, bridge secrets, databases, logs, backups and TLS files.
- Added explicit trust boundaries and deployment hardening guidance.
- Bridge plugin rejects unauthenticated requests and limits batch sizes and input ranges.
- Added CSRF protection, secure session cookies and restrictive security headers to the admin application.
