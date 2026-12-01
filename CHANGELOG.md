# Changelog

All notable changes to this project are documented here.

## [2.0.2] - 2026-12-01

### Fixed

- Restored upstream `PlayerStateReplication` behavior so PlayerState snapshots are not filtered by `levelId` during friend teleport and cross-level transitions.
- Verified friend teleport reaches the target level for both players after the UDP room restart.

### Changed

- Kept `/account/join_friend_game` on the raw HTTP passthrough path so the proxy does not rewrite the teleport response body or transport headers.
- Retained the fork's XYSky RPC compatibility changes in `GameMessageDelivery`, `RpcRelay`, `NetRpcCodec`, `NetRpcRouter`, and `giftHandler`.

### Verification

- UDP service active after deployment with zero service restarts.
- HTTP proxy active after deployment with zero service restarts.
- The final test showed both players at the same target level.

## [Unreleased]

### Added

- Forked UDP room server from `that-sky-project/that-sky-xysky-udp`.
- Companion Flask admin panel with player, moderation, report, chat archive, mail, magic, season, MOTD, wax, monitoring, and trend views.
- MOTD/HTTP proxy with online-friend enhancement, friend-join handling, and account chat archive.
- Optional plugins for chat filtering, spam scoring, connection logging, and wax yield.
- systemd deployment examples with minimal write paths.
- Architecture documentation and SVG diagram.
- GitHub issue/PR templates and CI workflow.

### Security

- Removed hard-coded player identifiers and public address diagnostics.
- Replaced all example credentials and secrets with placeholders.
- Excluded databases, player data, logs, backups, TLS private keys, and proprietary binaries from the repository.
