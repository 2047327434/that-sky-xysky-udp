# Security Policy

## Supported versions

Security fixes are applied to the latest `main` branch. Older forks and
deployments are responsible for rebasing onto the latest changes.

## Reporting a vulnerability

Please **do not** open a public issue for security vulnerabilities.

Use GitHub's private vulnerability reporting (Security → Report a vulnerability)
or contact the repository maintainers privately. Include:

- affected component and version/commit
- a minimal reproduction or proof of concept
- impact and required preconditions
- suggested fix, if known

Do not include real player data, credentials, session tokens, private keys, or
production database dumps. Redact logs and identifiers.

## Scope

In scope:

- UDP room server (`src/`)
- admin panel (`admin/`)
- MOTD/HTTP proxy (`motd-proxy/`)
- plugins (`plugins/`)
- deployment units and example configuration

Out of scope:

- the proprietary account service binary (not distributed here)
- game client vulnerabilities
- social engineering
- denial-of-service against third-party infrastructure

## Deployment guidance

- Never commit `settings.json`, `.env`, TLS private keys, databases, logs, or backups.
- Run services with the least privilege required.
- Keep `ProtectSystem=strict` and add only the write paths you need.
- Put the admin panel behind TLS and a trusted network.
- Rotate secrets if a deployment is exposed.
- Review the AGPL-3.0 obligations before operating a modified public service.
