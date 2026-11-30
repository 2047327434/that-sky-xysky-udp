import json
import os
import sqlite3
import sys
import time

request = json.load(sys.stdin)
user_id = request.get('user_id') or request.get('user')
if not isinstance(user_id, str) or not user_id:
    raise ValueError('missing user')

database_path = os.environ.get('XYSKY_DATABASE', '/opt/xysky/data/db/sky.db')
with sqlite3.connect(f'file:{database_path}?mode=ro', uri=True) as database:
    rows = database.execute(
        "SELECT f.friend_id FROM friendships f JOIN player_status p ON p.user_id=f.friend_id "
        "WHERE f.user_id=? AND f.soft_deleted=0 AND f.blocked=0 "
        "AND p.is_online=1 AND p.joinable=1 AND p.last_seen>=? ORDER BY f.friend_id",
        (user_id, int(time.time()) - 120),
    ).fetchall()

json.dump({'online_friends': [row[0] for row in rows]}, sys.stdout, separators=(',', ':'))
