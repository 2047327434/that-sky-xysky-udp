#!/usr/bin/env python3
"""Create the shared secret consumed by the XYSky admin-bridge plugin."""

import argparse
import json
import os
import secrets
import sys
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description="Create an admin_bridge.json secret file.")
    parser.add_argument("--output", default="/opt/xysky/data/server/admin_bridge.json",
                        help="Destination secret file. The plugin reads ADMIN_BRIDGE_SECRET_FILE.")
    parser.add_argument("--force", action="store_true", help="Overwrite an existing secret file.")
    args = parser.parse_args()

    output = Path(args.output).expanduser()
    if output.exists() and not args.force:
        print(f"Refusing to overwrite existing file: {output}", file=sys.stderr)
        return 1

    output.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    payload = {"secret": secrets.token_hex(32)}
    descriptor = os.open(output, os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        json.dump(payload, handle)
        handle.write("\n")
    os.chmod(output, 0o600)
    print(f"Wrote shared bridge secret to {output} (mode 600).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
