#!/usr/bin/env python3
"""Generate a settings.json file for Skyline Admin Console."""

import argparse
import getpass
import json
import os
import secrets
import sys
import tempfile
from pathlib import Path

from werkzeug.security import generate_password_hash


def main() -> int:
    parser = argparse.ArgumentParser(description="Create an admin settings file with a scrypt password hash.")
    parser.add_argument("--output", default="config/settings.json", help="Destination settings.json path.")
    parser.add_argument("--username", default="admin", help="Administrator login name.")
    parser.add_argument("--force", action="store_true", help="Overwrite an existing settings file.")
    args = parser.parse_args()

    output = Path(args.output).expanduser()
    if output.exists() and not args.force:
        print(f"Refusing to overwrite existing file: {output}", file=sys.stderr)
        return 1

    password = getpass.getpass("Admin password: ")
    if len(password) < 12:
        print("Password must contain at least 12 characters.", file=sys.stderr)
        return 1
    if password != getpass.getpass("Repeat password: "):
        print("Passwords do not match.", file=sys.stderr)
        return 1

    settings = {
        "ADMIN_USER": args.username,
        "PASSWORD_HASH": generate_password_hash(password),
        "SECRET_KEY": secrets.token_hex(32),
    }

    output.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=".settings-", dir=output.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(settings, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary, 0o600)
        os.replace(temporary, output)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)

    print(f"Wrote {output} (mode 600).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
