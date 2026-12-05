# Changelog

All notable changes to Skyline Admin Console are documented here. The format follows Keep a Changelog and the project uses Semantic Versioning.

## [Unreleased]

### Added

- `launcher/`: Android launcher app (Java, no AndroidX) that logs in against `/launcher/oauth_signin`, stores one session per server, and launches the installed client with the account passed as Intent extras.
- `.github/workflows/launcher.yml`: builds the debug APK and uploads it as an artifact.

## [2.9.0] - 2026-12-06

### Added

- Launcher accounts (`launcher_accounts`, `launcher_codes` in `ADMIN_STATE_DB`) with an admin page at `/admin/launcher` to issue, disable, reset and delete them.
- Public launcher login flow: `GET/POST /launcher/oauth_signin` renders the credential page, `GET /launcher/oauth_redirect` consumes a one-time code and returns `{id, token, alias, expires_at}`.
- Bridge actions `launcher-session` (official `sessionRepository.createSession`) and `session-delete` (single session removal through `api.database`).
- `plugins/launcher-auth.js`: accepts a launcher session token at `POST /account/auth/login` when the request type is `Twitch` or `Launcher`, and falls back to the official handler otherwise.
- `docs/launcher-zh.md` describing the contract, tables, shell-side changes and troubleshooting.

### Notes

- Official `createSession` hashes the token internally, so the bridge must pass the raw token; passing a pre-hashed value results in a double hash and HTTP 401 on login.

## [2.8.0] - 2026-12-06

### Added

- `plugins/account-link.js`: game-side Huawei account binding on `POST /account/link_external`, a route the upstream server does not implement. Validates the player session through `sessionRepository`, verifies the Huawei `id_token` against JWKS (RS256, `iss`, `aud`, `exp`), rejects conflicting binds, and writes through `userBindRepository`.
- Bridge actions for daily quest operations: `daily-stats`, `daily-schedule`, `player-tasks-reset`, `player-tasks-expire`, `quest-detail`, `quest-completions`, `quest-reset`, `quest-collect`, `quest-expire`, `quest-fail-dailies`.
- Bridge actions for event operations: `event-schedule-at`, `event-preview-schedule`, plus `season-progress`.
- Chat archive keyword search on `/admin/chat-messages` (`q`), with escaping for `\`, `%` and `_` and keyword preservation across pages.
- `docs/huawei-login-zh.md` covering official Huawei login flows, the binding contract, validation chain and troubleshooting.

### Changed

- Daily quest page shows the current lineup with per-task active/completed/claimed/failed counts and a regenerate button.
- Quest progress page shows quest names, type, status, completion requirements and expiry, and exposes one-click reset/expire buttons instead of raw forms.
- Event schedule and event preview pages became operational views: choose a Beijing time and read active / upcoming / ended events.
- Season schedule now follows the upstream format: `anchors` with `anchor` + `offset` + `duration` in minutes, every `season_apXX` collection stays enabled, and saving only touches the target season's anchor, main window and shop event.
- Season save reloads the event engine and rolls the file back when the engine rejects the result, instead of restarting the account service.

### Fixed

- Operation results no longer stay on every page: the result panel consumes the session value once.
- Season reload verification compares `anchor`/`offset`/`duration` snapshots instead of requiring `at`.
- `event-write` now fails with an explicit message, since multi-file event config cannot be saved as one document.

### Removed

- The `season_finalize` response rewrite experiment, which made clients reject requests as illegal.

## [2.7.0] - 2026-12-05

### Added

- Docker deployment for the Admin dashboard, QWD (Hermes room manager) and the ColorSky Rust UDP nodes: multi-stage images, a single `docker-compose.yml` orchestrating the three services on host networking, and a `docs/docker-zh.md` guide.
- GitHub Actions `docker` workflow that builds and pushes the three images to GHCR on tag push or manual dispatch.
- ColorSky container runs multiple room processes via supervisord (one process per room, ports `19133-19162` by default).
- Admin container forwards host systemd over the D-Bus socket so it can keep monitoring and managing host services.

### Changed

- Player report resolve/dismiss decisions now persist to the independent `report_decisions` table in `ADMIN_STATE_DB` instead of writing the main database; report bans still use the official `infraction-create` API.
- Admin copy no longer exposes implementation or official API internals in the UI.

## [2.6.0] - 2026-12-05

### Security

- Eliminated the WAL split-brain root cause: `chat-commands`, `new-player-emotes` and `collectible-level-12` no longer open the main `sky.db` with a second `node:sqlite` runtime. Wing names load from `map_defs.json`, bundle grants are detected through the official `playerDataRepository`, and the one-off level-12 migration plugin is now a no-op. The WAL/SHM unlink interception shim is no longer required.

### Changed

- Admin player writes migrated to official bridge actions: progress edits (`progress-operation`), one-click unlock (`unlock-batch`), revoke all sessions (`session-revoke-all`), magic mails (`magic-send`), global mail (`message-broadcast`) and social feed state (`social-state`).
- Admin audit events moved to the independent `ADMIN_STATE_DB` (`/opt/xysky-admin/state/admin.db`) instead of the main database.
- Admin main-database connections open read-only (`mode=ro`) and skip schema/trigger initialization while XYSky is running.
- Overview “有效在线” now reads the official `admin-bridge` `online` action (official WebSocket connections) instead of the SQLite `player_status` window; if the official read fails, the metric shows `—` instead of a stale database value.
- Social content moderation now uses the official `socialFeedRepository.updateFeedState` state (`normal`/`deleted`) instead of the private `is_poisoned` flag.

### Removed

- Single-session revoke, report-state write-back and the new-player bundle toggle no longer write the main database while XYSky is running; they now require a maintenance window until upstream exposes equivalent APIs.

## [2.5.0] - 2026-12-05

### Added

- Operational infraction dashboard: violation and punishment statistics, active-ban account counts and details, one-click unban through the official bridge, preset punishment types/reasons, and hour/day duration choices instead of raw timestamps.

## [2.4.0] - 2026-12-05

### Added

- Admin message moderation queue built on the independent chat archive: seeded 270-term list across politics, sexual, minor, crime, abuse and self-harm categories; normalized homophone/variant matching; all hits enter a review queue without automatically hiding messages; P0/P1/P2 filters; claim/release lease; player-level history and official `infraction-create` bans.

### Security

- Moderation evidence is retained for 30 days, claim actions are CSRF-protected, and ban actions use the official admin-bridge API with an audit event.

## [2.3.0] - 2026-12-05

### Added

- QWD node management at `/admin/nodes` with node/room/player visibility, capacity and heartbeat status, same-level merge recommendations, and a CSRF-protected force merge through QWD `/debug/move` without opening or writing the main database.
- QWD debug-token support through `QWD_DEBUG_TOKEN` (plus `QWD_MONITOR_HOST` and `QWD_MONITOR_PORT`) for both monitor sampling and node management.
- Admin monitoring now covers the 30 ColorSky UDP rooms on ports `19133-19162` and maps their systemd unit names correctly.
- Chat archive moved to the admin bridge layer: `onPlayerChat` writes to the independent `/opt/xysky-admin/state/chat_archive.db`, keeps a rolling 30-day window, and no longer writes the main `sky.db` archive table.
- Report handling reads the new archive, shows the reported player's recent messages as sender or recipient, highlights the report message by ID or text, and links to the player's full 30-day chat history.
- `admin-bridge` `metrics` action using official repositories and WebSocket online IDs for aggregate trend samples.
- Social moderation workspace: content KPI overview, state/author/keyword/pool filters, sorting, pagination, bulk hide/restore and direct links to the matching report queue; report queue adds KPI counts, reporter/social-feed/keyword filters, open-first ordering and pagination.
- Admin navigation now links directly to content moderation, report handling and chat archive; moderation pages cross-link to each other and keep filter state in pagination.
- `chat-commands` v1.8.6 supports `/指令 货币 活动代币 <数量>` as an alias for the configured current event currency, with the existing official repository write and `inbox_attachment.update_currency` WebSocket delivery.
- `chat-commands` v1.8.4 raises the permanent-wing cap from 13 to 128 and the total wing limit from 141 to 256; `/指令 光翼` validates and generates additional `s_xxxx` permanent wings as needed.
- `chat-commands` v1.8.3 currency claim commands: `/指令 货币`, `/指令 货币 <货币名>` and `/指令 货币 <货币名> <数量>`, with a concise help menu that explicitly lists the season-candle format, `/指令 货币 全部` full list and a 99,999 balance cap. `季节蜡烛`, `奇妙之旅限定蜡烛` and `season_candle` resolve to the same currency.
- Currency claims push the official `inbox_attachment.update_currency` WebSocket message after the repository write, so online clients update immediately without changing any WS interface.
- `admin-bridge` maintenance action `currency-zero-all` for zeroing every currency field through the official repository.

### Fixed

- Chat archive defaults to the last 30 days instead of 24 hours, shows the latest archived message time, and links to the 30-day view when the selected range is empty; archived messages older than 24 hours no longer make the timeline appear unavailable.
- Reports now use the independent chat archive and preserve the report-quoted message through both ID and message text matching.
- Trend samples now read aggregate metrics from the official `metrics` bridge action instead of opening `sky.db`; failed official reads skip the sample rather than writing a misleading zero.

### Changed

- SQLite quick checks run every 15 minutes instead of daily; consistent backups run every two hours and retain 48 files instead of 14.
- Trend samples are stored in `/opt/xysky-admin/state/trends.db` through the `xysky-admin-trends` timer, keeping the main database out of the sampling path.
- The admin chat page filters by player ID across both sender and recipient IDs.
- Android client repack documentation and the bootloader patch helper are included for operators who need to point a client at their own service endpoint.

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
