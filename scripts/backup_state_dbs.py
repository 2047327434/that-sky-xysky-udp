#!/usr/bin/env python3
"""Consistent backups for the admin state databases (votes, chat archive, admin)."""

import argparse
import os
import sqlite3
import time
from pathlib import Path

DEFAULT_DATABASES = (
    '/opt/xysky-admin/state/season_vote.db',
    '/opt/xysky-admin/state/chat_archive.db',
    '/opt/xysky-admin/state/behavior_watch.db',
    '/opt/xysky-admin/state/admin.db',
)


def backup_one(source, target_dir, stamp):
    target = target_dir / f'{source.stem}-{stamp}.db'
    with sqlite3.connect(f'file:{source}?mode=ro', uri=True, timeout=10) as src:
        with sqlite3.connect(target) as dst:
            src.backup(dst)
    os.chmod(target, 0o600)
    return target


def prune(target_dir, source, retain):
    if retain <= 0:
        return
    files = sorted(target_dir.glob(f'{source.stem}-*.db'))
    for path in files[:-retain]:
        try:
            path.unlink()
        except OSError:
            pass


def main():
    parser = argparse.ArgumentParser(description='备份后台状态数据库')
    parser.add_argument('--db', action='append', default=None, help='数据库路径，可重复；默认备份全部状态库')
    parser.add_argument('--dir', default='/opt/xysky/backups/state', help='备份目录')
    parser.add_argument('--retain', type=int, default=48, help='每个库保留的备份份数')
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()

    target_dir = Path(args.dir)
    databases = [Path(item) for item in (args.db or DEFAULT_DATABASES)]
    if args.dry_run:
        for source in databases:
            print(f'would back up {source} -> {target_dir}')
        return
    target_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(target_dir, 0o700)
    stamp = time.strftime('%Y%m%d-%H%M%S')
    for source in databases:
        if not source.is_file():
            print(f'skip missing {source}')
            continue
        try:
            target = backup_one(source, target_dir, stamp)
            prune(target_dir, source, args.retain)
            print(f'backup {source.name} -> {target.name}')
        except sqlite3.Error as error:
            print(f'failed {source}: {error}')


if __name__ == '__main__':
    main()
