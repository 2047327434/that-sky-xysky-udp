#!/usr/bin/env python3
"""Consistent SQLite backup and integrity checks for the XYSky database."""

import argparse
import os
import shutil
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

DEFAULT_DB = "/opt/xysky/data/db/sky.db"
DEFAULT_BACKUP_DIR = "/opt/xysky/backups/auto"


def connect_readonly(path):
    uri = f"file:{path}?mode=ro"
    con = sqlite3.connect(uri, uri=True, timeout=10)
    con.execute("PRAGMA busy_timeout=10000")
    con.execute("PRAGMA query_only=ON")
    return con


def query_one(con, sql):
    row = con.execute(sql).fetchone()
    return row[0] if row else None


def backup(args):
    source = Path(args.db)
    backup_dir = Path(args.backup_dir)
    if not source.is_file():
        print(f"source database not found: {source}", file=sys.stderr)
        return 1
    if args.retain < 1:
        print("--retain must be at least 1", file=sys.stderr)
        return 1

    backup_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    destination = backup_dir / f"sky-{stamp}.db"
    temporary = backup_dir / f".{destination.name}.tmp"

    try:
        temporary.unlink(missing_ok=True)
        src = connect_readonly(source)
        dst = sqlite3.connect(temporary)
        try:
            src.backup(dst)
            check = query_one(dst, "PRAGMA quick_check")
            users = query_one(dst, "SELECT COUNT(*) FROM users")
            dst.commit()
        finally:
            dst.close()
            src.close()

        if check != "ok":
            temporary.unlink(missing_ok=True)
            print(f"backup failed quick_check: {check}", file=sys.stderr)
            return 1
        os.replace(temporary, destination)
        os.chmod(destination, 0o600)
        print(
            f"backup={destination} bytes={destination.stat().st_size} "
            f"users={users} quick_check=ok",
            flush=True,
        )
    except Exception as exc:
        temporary.unlink(missing_ok=True)
        print(f"backup failed: {exc}", file=sys.stderr)
        return 1

    backups = sorted(
        backup_dir.glob("sky-*.db"),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    for old in backups[args.retain:]:
        try:
            old.unlink()
            print(f"removed={old}", flush=True)
        except OSError as exc:
            print(f"failed to remove {old}: {exc}", file=sys.stderr)
    return 0


def check(args):
    source = Path(args.db)
    if not source.is_file():
        print(f"source database not found: {source}", file=sys.stderr)
        return 1

    try:
        con = connect_readonly(source)
        try:
            journal_mode = query_one(con, "PRAGMA journal_mode")
            synchronous = query_one(con, "PRAGMA synchronous")
            quick = query_one(con, "PRAGMA quick_check")
            users = query_one(con, "SELECT COUNT(*) FROM users")
            latest = query_one(con, "SELECT user_id FROM users ORDER BY created_at DESC LIMIT 1")
            integrity = None
            foreign_keys = None
            if args.full:
                integrity = query_one(con, "PRAGMA integrity_check")
                foreign_keys = len(con.execute("PRAGMA foreign_key_check").fetchall())
        finally:
            con.close()
    except Exception as exc:
        print(f"check failed: {exc}", file=sys.stderr)
        return 2

    wal = source.with_name(source.name + "-wal")
    wal_bytes = wal.stat().st_size if wal.is_file() else 0
    usage = shutil.disk_usage(source.parent)
    free_percent = usage.free / usage.total * 100 if usage.total else 0

    print(
        f"journal_mode={journal_mode} synchronous={synchronous} "
        f"quick_check={quick} users={users} latest={latest} "
        f"wal_bytes={wal_bytes} free_percent={free_percent:.1f}",
        flush=True,
    )
    if integrity is not None:
        print(f"integrity_check={integrity} foreign_key_violations={foreign_keys}", flush=True)
        if integrity != "ok" or foreign_keys:
            return 1
    if quick != "ok":
        return 1
    if free_percent < args.min_free_percent:
        print(
            f"free disk below threshold: {free_percent:.1f}% < {args.min_free_percent:.1f}%",
            file=sys.stderr,
        )
        return 1
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default=os.environ.get("XYSKY_DATABASE", DEFAULT_DB))
    sub = parser.add_subparsers(dest="command", required=True)

    backup_parser = sub.add_parser("backup", help="create a consistent online backup")
    backup_parser.add_argument("--backup-dir", default=DEFAULT_BACKUP_DIR)
    backup_parser.add_argument("--retain", type=int, default=14)
    backup_parser.set_defaults(func=backup)

    check_parser = sub.add_parser("check", help="run read-only integrity checks")
    check_parser.add_argument("--full", action="store_true", help="run integrity_check and foreign_key_check")
    check_parser.add_argument("--min-free-percent", type=float, default=10.0)
    check_parser.set_defaults(func=check)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
