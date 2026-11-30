# Contributing

Thanks for your interest in improving Skyline Server.

## Before you start

- Read [README.md](README.md), [SECURITY.md](SECURITY.md), and [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).
- Do not include real credentials, player data, chat logs, databases, TLS private keys, or game assets in issues, commits, or pull requests.
- For security issues, follow [SECURITY.md](SECURITY.md) instead of opening a public issue.

## Development workflow

1. Fork the repository.
2. Create a topic branch:
   ```bash
   git checkout -b feat/short-description
   ```
3. Make focused changes. Avoid unrelated refactors.
4. Run the relevant checks:
   ```bash
   npm ci
   npm test

   cd admin
   python3 -m venv venv
   . venv/bin/activate
   pip install -r requirements.txt
   python -m unittest test_app
   ```
5. Commit with a clear message:
   ```bash
   git commit -m "feat: add ..."
   ```
6. Open a pull request describing:
   - what changed and why
   - how you tested it
   - any configuration or migration impact
   - security/privacy considerations

## Code style

- Follow the existing style in each component.
- Keep JavaScript ES modules, 2-space indentation, and existing import ordering.
- Keep Python 3.10+ compatible and use 4-space indentation.
- Do not add secrets or environment-specific values to source files. Use example configuration and environment variables.
- Do not add game assets or player data.

## Commit messages

Use conventional prefixes where possible:

- `feat:` new behavior
- `fix:` bug fix
- `docs:` documentation
- `refactor:` internal change without behavior change
- `test:` test-only change
- `chore:` maintenance

## License

By contributing, you agree that your contributions are licensed under the repository's AGPL-3.0 license.
