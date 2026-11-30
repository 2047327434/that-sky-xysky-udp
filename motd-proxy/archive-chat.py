import json
import os
import sqlite3
import sys
import time


def reject(reason):
    print(f'chat archive rejected reason={reason}', file=sys.stderr)
    raise SystemExit(2)


payload = json.load(sys.stdin)
if not isinstance(payload, dict):
    raise ValueError('invalid chat archive payload')

message_id = payload.get('message_id')
sender_id = payload.get('sender_id')
recipient_id = payload.get('recipient_id')
message = payload.get('message')
if not all(isinstance(value, str) and value for value in (message_id, sender_id, recipient_id, message)):
    reject('fields')
if len(message_id) > 128 or len(sender_id) > 128 or len(recipient_id) > 128 or len(message.encode('utf-8')) > 8192:
    reject('length')

now = int(time.time())
database_path = os.environ.get('XYSKY_DATABASE', '/opt/xysky/data/db/sky.db')
with sqlite3.connect(database_path, timeout=3) as database:
    database.execute('PRAGMA busy_timeout=3000')
    sender = database.execute('SELECT 1 FROM users WHERE user_id=?', (sender_id,)).fetchone()
    recipient = database.execute('SELECT 1 FROM users WHERE user_id=?', (recipient_id,)).fetchone()
    if not sender:
        reject('sender')
    if not recipient:
        reject('recipient')
    database.execute(
        'INSERT OR IGNORE INTO player_chat_archive(message_id,sender_id,recipient_id,channel,level_id,message,sent_at,stored_at) '
        'VALUES (?,?,?,?,?,?,?,?)',
        (message_id, sender_id, recipient_id,
         payload.get('channel') if isinstance(payload.get('channel'), str) else None,
         payload.get('level_id') if isinstance(payload.get('level_id'), str) else None,
         message, now, now),
    )
    database.execute('DELETE FROM player_chat_archive WHERE sent_at < ?', (now - 30 * 86400,))
