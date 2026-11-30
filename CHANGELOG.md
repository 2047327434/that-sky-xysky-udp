# Changelog

All notable changes to this project are documented here.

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
