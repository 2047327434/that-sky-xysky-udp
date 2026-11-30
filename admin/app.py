import difflib
import fcntl
import functools
import hashlib
import hmac
import http.client
import json
import math
import os
import re
import secrets
import sqlite3
import subprocess
import tempfile
import threading
import time
import uuid
from collections import deque
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

from flask import Flask, abort, flash, g, jsonify, redirect, render_template, request, session, url_for
from itsdangerous import BadSignature, URLSafeTimedSerializer
from werkzeug.security import check_password_hash

import season_editor


SERVICES = (
    ('sky-xysky', '账号服务', 'HTTP / WebSocket'),
    ('sky-xysky-udp', '实时游戏服务', 'ENet / UDP'),
)
PAGE_SIZE = 20
ONLINE_WINDOW_SECONDS = 120
MONITOR_UNITS = (
    ('sky-xysky', '账号服务'),
    ('sky-xysky-udp', '实时游戏服务'),
    ('xysky-motd-proxy', 'HTTP/WS 代理'),
    ('xysky-admin', '管理后台'),
)
MONITOR_PORTS = (
    ('SSH', 22, 'tcp'),
    ('HTTP/WS 代理', 80, 'tcp'),
    ('管理后台 HTTPS', 8443, 'tcp'),
    ('旧版代理入口', 25565, 'tcp'),
    ('账号服务内部端口', 18080, 'tcp'),
    ('实时游戏 UDP', 19132, 'udp'),
    ('历史 TCP 入口', 8000, 'tcp'),
    ('历史 UDP 入口', 9312, 'udp'),
    ('未启用 HTTPS 配置端口', 25566, 'tcp'),
)
SEASON_NAMES = {
    'season_01': '感恩季（春季）', 'season_02': '感恩季',
    'season_03': '追光季', 'season_04': '归属季', 'season_05': '音韵季',
    'season_06': '魔法季', 'season_07': '圣岛季', 'season_08': '预言季',
    'season_09': '梦想季', 'season_10': '集结季', 'season_11': '小王子季',
    'season_12': '风行季', 'season_13': '深渊季', 'season_14': '表演季',
    'season_16': '欧若拉季', 'season_17': '追忆季', 'season_18': '夜行季',
    'season_19': '拾光季', 'season_20': '归巢季', 'season_21': '九色鹿季',
    'season_22': '筑巢季', 'season_23': '二重奏季', 'season_24': '姆明季',
    'season_25': '彩染季', 'season_26': '青鸟季', 'season_27': '双星季：暮星篇',
    'season_28': '迁徙季', 'season_29': '织光季', 'season_30': '狂欢季',
    'season_31': '梵高季', 'season_32': '珍珠季',
}


WHITEBIRD_HAIR_ID = 298050356
WHITEBIRD_MASK_ID = 570479295


class MonitorSampler:
    def __init__(self, app):
        self.app = app
        self.lock = threading.Lock()
        self.cached_at = 0.0
        self.cached = None
        self.cpu_previous = None
        self.network_previous = None
        self.service_cpu_previous = {}
        self.logs_cached_at = 0.0
        self.logs_cached = {'available': False, 'window_seconds': 300, 'error_count': None, 'authorization_count': None}

    def snapshot(self):
        now = time.monotonic()
        with self.lock:
            if self.cached is not None and now - self.cached_at < 0.8:
                return self.cached
            host = self._host()
            services = self._services(now, host['uptime_seconds'])
            network = self._network(now)
            ports = self._ports()
            game = self._game()
            faults = self._faults(now)
            self.cached = {'sampled_at': int(time.time()), 'host': host, 'services': services,
                           'network': network, 'ports': ports, 'game': game, 'faults': faults}
            self.cached_at = now
            return self.cached

    def _host(self):
        result = {'cpu_percent': None, 'load': None, 'memory': None, 'swap': None,
                  'disk': None, 'uptime_seconds': None}
        try:
            values = {}
            for line in Path('/proc/meminfo').read_text().splitlines():
                key, raw = line.split(':', 1)
                values[key] = int(raw.strip().split()[0]) * 1024
            total = values.get('MemTotal')
            available = values.get('MemAvailable')
            if total is not None and available is not None:
                used = total - available
                result['memory'] = {'total_bytes': total, 'used_bytes': used,
                                    'used_percent': round(used * 100 / total, 1) if total else None}
            swap_total = values.get('SwapTotal')
            swap_free = values.get('SwapFree')
            if swap_total is not None and swap_free is not None:
                swap_used = swap_total - swap_free
                result['swap'] = {'total_bytes': swap_total, 'used_bytes': swap_used,
                                  'used_percent': round(swap_used * 100 / swap_total, 1) if swap_total else 0}
        except (OSError, ValueError, IndexError, ZeroDivisionError):
            self.app.logger.warning('读取主机内存监控指标失败')
        try:
            counters = [int(value) for value in Path('/proc/stat').read_text().splitlines()[0].split()[1:]]
            total_ticks = sum(counters[:8])
            idle_ticks = sum(counters[3:5])
            if self.cpu_previous is not None:
                total_delta = total_ticks - self.cpu_previous[0]
                idle_delta = idle_ticks - self.cpu_previous[1]
                if total_delta > 0:
                    result['cpu_percent'] = round(max(0, total_delta - idle_delta) * 100 / total_delta, 1)
            self.cpu_previous = (total_ticks, idle_ticks)
        except (OSError, ValueError, IndexError):
            self.app.logger.warning('读取主机 CPU 监控指标失败')
        try:
            result['load'] = [float(value) for value in Path('/proc/loadavg').read_text().split()[:3]]
            result['uptime_seconds'] = round(float(Path('/proc/uptime').read_text().split()[0]), 1)
        except (OSError, ValueError, IndexError):
            self.app.logger.warning('读取主机负载或运行时长失败')
        try:
            stat = os.statvfs('/')
            total_bytes = stat.f_blocks * stat.f_frsize
            free_bytes = stat.f_bavail * stat.f_frsize
            used_bytes = total_bytes - free_bytes
            result['disk'] = {'total_bytes': total_bytes, 'used_bytes': used_bytes,
                              'available_bytes': free_bytes,
                              'used_percent': round(used_bytes * 100 / total_bytes, 1) if total_bytes else None}
        except OSError:
            self.app.logger.warning('读取主机磁盘监控指标失败')
        return result

    def _services(self, now, uptime_seconds):
        properties = 'Id,ActiveState,SubState,MainPID,ActiveEnterTimestampMonotonic,NRestarts,CPUUsageNSec,MemoryCurrent'
        command = ['systemctl', 'show', '--no-pager', f'--property={properties}', *(unit for unit, _ in MONITOR_UNITS)]
        records = {}
        try:
            result = subprocess.run(command, capture_output=True, text=True, timeout=2, check=False)
            if result.returncode == 0:
                current = {}
                for line in result.stdout.splitlines() + ['']:
                    if not line:
                        if current.get('Id'):
                            records[current['Id'].removesuffix('.service')] = current
                        current = {}
                        continue
                    key, separator, value = line.partition('=')
                    if not separator:
                        continue
                    if key == 'Id' and current.get('Id'):
                        records[current['Id'].removesuffix('.service')] = current
                        current = {}
                    current[key] = value
        except (OSError, subprocess.TimeoutExpired):
            pass
        services = []
        for unit, label in MONITOR_UNITS:
            record = records.get(unit, {})
            active = record.get('ActiveState')
            pid = self._integer(record.get('MainPID'))
            active_since = self._integer(record.get('ActiveEnterTimestampMonotonic'))
            if active_since is not None and active_since >= 1 << 63:
                active_since = None
            cpu_ns = self._integer(record.get('CPUUsageNSec'))
            memory = self._integer(record.get('MemoryCurrent'))
            if cpu_ns is not None and cpu_ns >= 1 << 63:
                cpu_ns = None
            if memory is not None and memory >= 1 << 63:
                memory = None
            cpu_percent = None
            previous = self.service_cpu_previous.get(unit)
            if cpu_ns is not None and previous is not None and now > previous[0]:
                cpu_percent = round(max(0, cpu_ns - previous[1]) /
                                    ((now - previous[0]) * 10_000_000 * (os.cpu_count() or 1)), 1)
            if cpu_ns is not None:
                self.service_cpu_previous[unit] = (now, cpu_ns)
            services.append({
                'name': unit, 'label': label, 'state': active, 'sub_state': record.get('SubState'),
                'active': True if active == 'active' else False if active is not None else None,
                'pid': pid if pid else None,
                'uptime_seconds': round(max(0, uptime_seconds - active_since / 1_000_000), 1)
                    if active == 'active' and active_since is not None and uptime_seconds is not None else None,
                'restart_count': self._integer(record.get('NRestarts')),
                'cpu_percent': cpu_percent, 'memory_bytes': memory,
            })
        return services

    def _network(self, now):
        interfaces = []
        try:
            for line in Path('/proc/net/dev').read_text().splitlines()[2:]:
                name, raw = line.split(':', 1)
                name = name.strip()
                if name == 'lo':
                    continue
                values = [int(value) for value in raw.split()]
                interfaces.append((name, values[0], values[8]))
        except (OSError, ValueError, IndexError):
            return {'available': False, 'interfaces': [], 'rx_bytes_per_second': None, 'tx_bytes_per_second': None}
        elapsed = now - self.network_previous[0] if self.network_previous else None
        previous = self.network_previous[1] if self.network_previous else {}
        current = {name: (rx, tx) for name, rx, tx in interfaces}
        output = []
        total_rx = total_tx = 0.0
        for name, rx, tx in interfaces:
            old = previous.get(name)
            rx_rate = round(max(0, rx - old[0]) / elapsed, 1) if old and elapsed and elapsed > 0 else None
            tx_rate = round(max(0, tx - old[1]) / elapsed, 1) if old and elapsed and elapsed > 0 else None
            if rx_rate is not None:
                total_rx += rx_rate
                total_tx += tx_rate
            output.append({'name': name, 'rx_bytes_per_second': rx_rate, 'tx_bytes_per_second': tx_rate})
        self.network_previous = (now, current)
        return {'available': True, 'interfaces': output,
                'rx_bytes_per_second': round(total_rx, 1) if elapsed else None,
                'tx_bytes_per_second': round(total_tx, 1) if elapsed else None}

    def _ports(self):
        listeners = set()
        for filename, protocol in (('/proc/net/tcp', 'tcp'), ('/proc/net/tcp6', 'tcp'),
                                   ('/proc/net/udp', 'udp'), ('/proc/net/udp6', 'udp')):
            try:
                for line in Path(filename).read_text().splitlines()[1:]:
                    columns = line.split()
                    local_port = int(columns[1].rsplit(':', 1)[1], 16)
                    remote_port = int(columns[2].rsplit(':', 1)[1], 16)
                    if (protocol == 'udp' and remote_port == 0) or (protocol == 'tcp' and columns[3] == '0A'):
                        listeners.add((protocol, local_port))
            except (OSError, ValueError, IndexError):
                continue
        ports = []
        for label, number, protocol in MONITOR_PORTS:
            connect_ms = None
            http_status = None
            if protocol == 'tcp':
                started = time.monotonic()
                if number == 80:
                    connection = http.client.HTTPConnection('127.0.0.1', number, timeout=0.5)
                    try:
                        connection.request('HEAD', '/')
                        response = connection.getresponse()
                        http_status = response.status
                        response.close()
                        connect_ms = round((time.monotonic() - started) * 1000, 1)
                    except (OSError, http.client.HTTPException):
                        pass
                    finally:
                        connection.close()
            ports.append({'label': label, 'port': number, 'protocol': protocol,
                          'listening': (protocol, number) in listeners, 'connect_ms': connect_ms,
                          'probe': protocol == 'tcp' and number == 80, 'http_status': http_status})
        return ports

    def _game(self):
        database = Path(self.app.config['DATABASE'])
        result = {'available': False, 'user_count': None, 'online_count': None,
                  'database_bytes': None, 'wal_bytes': 0, 'shm_bytes': 0}
        try:
            result['database_bytes'] = database.stat().st_size
            for suffix, key in (('-wal', 'wal_bytes'), ('-shm', 'shm_bytes')):
                try:
                    result[key] = database.with_name(database.name + suffix).stat().st_size
                except FileNotFoundError:
                    pass
            with closing(sqlite3.connect(database.resolve().as_uri() + '?mode=ro', uri=True, timeout=0.25)) as connection:
                connection.execute('PRAGMA query_only=ON')
                result['user_count'] = connection.execute('SELECT COUNT(*) FROM users').fetchone()[0]
                try:
                    result['online_count'] = connection.execute(
                        'SELECT COUNT(*) FROM player_status WHERE is_online=1 AND joinable=1 AND last_seen>=?',
                        (int(time.time()) - ONLINE_WINDOW_SECONDS,),
                    ).fetchone()[0]
                except sqlite3.OperationalError:
                    pass
                result['available'] = True
        except (OSError, sqlite3.Error):
            self.app.logger.warning('读取游戏数据库监控指标失败')
        return result

    def _faults(self, now):
        if now - self.logs_cached_at >= 5:
            units = [unit for unit, _ in MONITOR_UNITS]
            command = ['journalctl', '--since', '5 minutes ago', '--no-pager', '--output=json', '-n', '200']
            for unit in units:
                command.extend(['--unit', unit])
            error_count = authorization_count = 0
            by_unit = {unit: 0 for unit, _ in MONITOR_UNITS}
            journal_available = False
            file_available = False
            try:
                result = subprocess.run(command, capture_output=True, text=True, timeout=2, check=False)
                if result.returncode == 0:
                    journal_available = True
                    for line in result.stdout.splitlines()[-200:]:
                        try:
                            entry = json.loads(line)
                        except ValueError:
                            continue
                        message = str(entry.get('MESSAGE', '')).lower()
                        priority = self._integer(entry.get('PRIORITY'))
                        if (priority is not None and priority <= 3) or any(term in message for term in ('error', 'failed', 'exception', 'denied')):
                            error_count += 1
                            unit = str(entry.get('_SYSTEMD_UNIT', ''))
                            if unit in by_unit:
                                by_unit[unit] += 1
                        if 'authorization' in message or 'heartbeat denied' in message:
                            authorization_count += 1
            except (OSError, subprocess.TimeoutExpired):
                pass
            for label, path in self.app.config['LOG_FILES'].items():
                try:
                    with open(path, 'rb') as log:
                        log.seek(0, os.SEEK_END)
                        size = log.tell()
                        log.seek(max(0, size - 524288))
                        lines = log.read().decode('utf-8', errors='replace').splitlines()
                    file_available = True
                    matching = [line.lower() for line in lines]
                    error_count += sum(any(term in line for term in ('error', 'failed', 'exception', 'denied')) for line in matching)
                    authorization_count += sum('authorization' in line or 'heartbeat denied' in line for line in matching)
                    if label == '账号服务':
                        by_unit['sky-xysky'] += sum(any(term in line for term in ('error', 'failed', 'exception', 'denied')) for line in matching)
                    elif label == '实时游戏服务':
                        by_unit['sky-xysky-udp'] += sum(any(term in line for term in ('error', 'failed', 'exception', 'denied')) for line in matching)
                except OSError:
                    continue
            if not journal_available:
                by_unit['xysky-motd-proxy'] = None
                by_unit['xysky-admin'] = None
            available = journal_available or file_available
            self.logs_cached = {'available': available, 'window_seconds': 300,
                                'error_count': error_count if available else None,
                                'authorization_count': authorization_count if available else None,
                                'by_unit': by_unit}
            self.logs_cached_at = now
        return self.logs_cached

    @staticmethod
    def _integer(value):
        try:
            return int(value)
        except (TypeError, ValueError):
            return None


def ensure_new_player_bundle_schema(database):
    path = Path(database).resolve().as_uri()
    with closing(sqlite3.connect(f'{path}?mode=rw', uri=True, timeout=10)) as writer, writer:
        writer.execute('BEGIN IMMEDIATE')
        writer.execute('CREATE TABLE IF NOT EXISTS new_player_bundle_settings (id INTEGER PRIMARY KEY CHECK(id=1), enabled INTEGER NOT NULL CHECK(enabled IN (0,1)))')
        writer.execute('INSERT OR IGNORE INTO new_player_bundle_settings(id,enabled) VALUES (1,0)')
        writer.execute('CREATE TABLE IF NOT EXISTS new_player_bundle_items (unlock_id TEXT PRIMARY KEY)')
        writer.execute('CREATE TABLE IF NOT EXISTS new_player_bundle_world (unlock_id TEXT NOT NULL, unlock_type TEXT NOT NULL, PRIMARY KEY(unlock_id,unlock_type))')
        writer.execute('CREATE TABLE IF NOT EXISTS new_player_bundle_wings (name TEXT PRIMARY KEY)')
        writer.execute('CREATE TABLE IF NOT EXISTS new_player_bundle_collectibles (collectible_id TEXT PRIMARY KEY, max_level INTEGER NOT NULL)')
        writer.execute('CREATE TABLE IF NOT EXISTS new_player_bundle_grants (user_id TEXT PRIMARY KEY, outfit_applied INTEGER NOT NULL DEFAULT 0)')
        writer.execute('''CREATE TRIGGER IF NOT EXISTS new_player_bundle_after_user_insert
            AFTER INSERT ON users
            WHEN COALESCE((SELECT enabled FROM new_player_bundle_settings WHERE id=1),0)=1
            BEGIN
                INSERT OR IGNORE INTO new_player_bundle_grants(user_id) VALUES (NEW.user_id);
                INSERT OR IGNORE INTO item_unlocks(user_id,unlock_id,unlock_type,source,ack,unlocked_at)
                    SELECT NEW.user_id,unlock_id,'outfit','spirit_unlock',1,unixepoch() FROM new_player_bundle_items;
                INSERT OR IGNORE INTO world_unlocks(user_id,unlock_id,unlock_type,source,ack,unlocked_at)
                    SELECT NEW.user_id,unlock_id,unlock_type,'status_service',1,unixepoch() FROM new_player_bundle_world;
                INSERT OR IGNORE INTO wing_buffs(user_id,name,collected,deposited,deposit_id,last_conversion,collected_at)
                    SELECT NEW.user_id,name,1,0,0,unixepoch(),unixepoch() FROM new_player_bundle_wings;
                INSERT OR IGNORE INTO collectibles(user_id,collectible_id,used,carrying,level,permanent_level,updated_at)
                    SELECT NEW.user_id,collectible_id,0,0,max_level,max_level,unixepoch() FROM new_player_bundle_collectibles;
                UPDATE outfits SET outfit_data=json_set(outfit_data,'$.hair.id',298050356,'$.mask.id',570479295),updated_at=unixepoch()
                    WHERE user_id=NEW.user_id;
                UPDATE new_player_bundle_grants SET outfit_applied=1
                    WHERE user_id=NEW.user_id AND EXISTS (SELECT 1 FROM outfits WHERE user_id=NEW.user_id);
            END''')
        writer.execute('''CREATE TRIGGER IF NOT EXISTS new_player_bundle_after_outfit_insert
            AFTER INSERT ON outfits
            WHEN EXISTS (SELECT 1 FROM new_player_bundle_grants WHERE user_id=NEW.user_id AND outfit_applied=0)
            BEGIN
                UPDATE outfits SET outfit_data=json_set(NEW.outfit_data,'$.hair.id',298050356,'$.mask.id',570479295),updated_at=unixepoch()
                    WHERE user_id=NEW.user_id;
                UPDATE new_player_bundle_grants SET outfit_applied=1 WHERE user_id=NEW.user_id;
            END''')


def ensure_chat_messages_schema(database):
    path = Path(database).resolve().as_uri()
    with closing(sqlite3.connect(f'{path}?mode=rw', uri=True, timeout=10)) as writer, writer:
        writer.execute('BEGIN IMMEDIATE')
        writer.execute('''CREATE TABLE IF NOT EXISTS player_chat_archive (
            message_id TEXT PRIMARY KEY,
            sender_id TEXT NOT NULL,
            recipient_id TEXT NOT NULL,
            channel TEXT,
            level_id TEXT,
            message TEXT NOT NULL,
            sent_at INTEGER NOT NULL,
            stored_at INTEGER NOT NULL
        )''')
        writer.execute('CREATE INDEX IF NOT EXISTS idx_chat_messages_time ON player_chat_archive(sent_at DESC, message_id DESC)')
        writer.execute('CREATE INDEX IF NOT EXISTS idx_chat_messages_sender_time ON player_chat_archive(sender_id, sent_at DESC, message_id DESC)')
        writer.execute('CREATE INDEX IF NOT EXISTS idx_chat_messages_recipient_time ON player_chat_archive(recipient_id, sent_at DESC, message_id DESC)')


def ensure_admin_insights_schema(database):
    path = Path(database).resolve().as_uri()
    with closing(sqlite3.connect(f'{path}?mode=rw', uri=True, timeout=10)) as writer, writer:
        writer.execute('BEGIN IMMEDIATE')
        writer.execute('''CREATE TABLE IF NOT EXISTS admin_audit_events (
            event_id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            actor TEXT NOT NULL,
            action TEXT NOT NULL,
            summary TEXT NOT NULL,
            details_json TEXT NOT NULL DEFAULT '{}',
            created_at INTEGER NOT NULL
        )''')
        writer.execute('CREATE INDEX IF NOT EXISTS idx_admin_audit_user_time ON admin_audit_events(user_id, created_at DESC, event_id DESC)')
        writer.execute('''CREATE TABLE IF NOT EXISTS admin_metric_samples (
            sample_at INTEGER PRIMARY KEY,
            user_count INTEGER NOT NULL,
            online_count INTEGER NOT NULL,
            candles_total INTEGER NOT NULL,
            wax_total INTEGER NOT NULL,
            season_candle_total INTEGER NOT NULL,
            prestige_total INTEGER NOT NULL
        )''')


def sample_admin_metrics(database='/opt/xysky/data/db/sky.db', now=None):
    now = int(time.time()) if now is None else int(now)
    sample_at = now // 300 * 300
    database = Path(database).resolve()
    with closing(sqlite3.connect(f'{database.as_uri()}?mode=ro', uri=True, timeout=3)) as reader:
        user_count = reader.execute('SELECT COUNT(*) FROM users').fetchone()[0]
        try:
            online_count = reader.execute(
                'SELECT COUNT(*) FROM player_status WHERE is_online=1 AND joinable=1 AND last_seen>=?',
                (now - ONLINE_WINDOW_SECONDS,),
            ).fetchone()[0]
        except sqlite3.OperationalError:
            online_count = 0
        totals = reader.execute(
            'SELECT COALESCE(SUM(candles),0),COALESCE(SUM(wax),0),'
            'COALESCE(SUM(season_candle),0),COALESCE(SUM(prestige),0) FROM currency'
        ).fetchone()
    with closing(sqlite3.connect(f'{database.as_uri()}?mode=rw', uri=True, timeout=5)) as writer, writer:
        writer.execute('BEGIN IMMEDIATE')
        writer.execute(
            'INSERT INTO admin_metric_samples(sample_at,user_count,online_count,candles_total,wax_total,season_candle_total,prestige_total) '
            'VALUES (?,?,?,?,?,?,?) ON CONFLICT(sample_at) DO UPDATE SET '
            'user_count=excluded.user_count,online_count=excluded.online_count,candles_total=excluded.candles_total,'
            'wax_total=excluded.wax_total,season_candle_total=excluded.season_candle_total,prestige_total=excluded.prestige_total',
            (sample_at, user_count, online_count, *totals),
        )
        writer.execute('DELETE FROM admin_metric_samples WHERE sample_at<?', (now - 90 * 86400,))
        writer.execute('DELETE FROM admin_audit_events WHERE created_at<?', (now - 30 * 86400,))
        writer.execute('DELETE FROM player_chat_archive WHERE sent_at<?', (now - 30 * 86400,))
    return sample_at


def insert_admin_audit(connection, user_id, actor, action, summary, details=None):
    connection.execute(
        'INSERT INTO admin_audit_events(user_id,actor,action,summary,details_json,created_at) VALUES (?,?,?,?,?,?)',
        (user_id, actor, action, summary, json.dumps(details or {}, ensure_ascii=False, separators=(',', ':'), allow_nan=False), int(time.time())),
    )


def create_app(config=None):
    app = Flask(__name__)
    app.config.update(
        DATABASE='/opt/xysky/data/db/sky.db',
        ITEM_CATALOG='/opt/xysky/data/clients/all_items.json',
        CONSUMABLE_DEFS='/opt/xysky/data/server/consumable_defs.json',
        LOCALIZABLE_STRINGS='/opt/xysky/data/clients/lang/163/zh_cn/Localizable.strings',
        MAP_DEFS='/opt/xysky/data/server/map_defs.json',
        COLLECT_DEFS='/opt/xysky/data/clients/CollectibleDefs.json',
        UNLOCK_PRESET='/opt/xysky-admin/unlock_preset.json',
        SEASON_FILE='/opt/xysky/data/events/season.yaml',
        EVENT_DIR='/opt/xysky/data/events',
        MOTD_FILE='/var/lib/xysky-motd/motd.json',
        WAX_YIELD_FILE='/opt/xysky/data/server/wax_yield.json',
        BUILD_VERSION_FILE='/opt/xysky/data/server/build_version.json',
        LOG_FILES={'账号服务': '/opt/xysky/xysky.log', '实时游戏服务': '/opt/xysky/xysky-udp/udp.log'},
        SESSION_COOKIE_SECURE=True,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE='Strict',
        MAX_CONTENT_LENGTH=16384,
        PERMANENT_SESSION_LIFETIME=3600,
    )
    if config is None:
        with open(os.environ.get('XYSKY_ADMIN_CONFIG', '/opt/xysky-admin/settings.json'), encoding='utf-8') as f:
            app.config.update(json.load(f))
    else:
        app.config.update(config)
    if not app.config.get('SECRET_KEY') or not app.config.get('ADMIN_USER') or not app.config.get('PASSWORD_HASH'):
        raise RuntimeError('后台认证配置不完整')
    ensure_new_player_bundle_schema(app.config['DATABASE'])
    ensure_admin_insights_schema(app.config['DATABASE'])
    ensure_chat_messages_schema(app.config['DATABASE'])

    attempts = {}
    attempts_lock = threading.Lock()
    monitor = MonitorSampler(app)

    def db():
        if 'db' not in g:
            path = quote(str(Path(app.config['DATABASE']).resolve()), safe='/')
            g.db = sqlite3.connect(f'file:{path}?mode=ro', uri=True, timeout=3)
            g.db.row_factory = sqlite3.Row
            g.db.execute('PRAGMA query_only=ON')
        return g.db

    @app.teardown_appcontext
    def close_db(error):
        connection = g.pop('db', None)
        if connection is not None:
            connection.close()

    def unlock_candidates():
        with open(app.config['ITEM_CATALOG'], encoding='utf-8') as f:
            catalog = json.load(f)
        with open(app.config['MAP_DEFS'], encoding='utf-8') as f:
            map_defs = json.load(f)['get_map_defs']
        with open(app.config['COLLECT_DEFS'], encoding='utf-8') as f:
            collect_defs = json.load(f)
        with open(app.config['UNLOCK_PRESET'], encoding='utf-8') as f:
            preset = json.load(f)
        item_names = [item['name'] for item in catalog if isinstance(item, dict) and item.get('name')]
        wing_names = [item['name'] for item in map_defs if item.get('type') == 'wing_buff' and item.get('name')]
        collect_rows = [(item['name'], item['max_level']) for item in collect_defs
                        if isinstance(item.get('name'), str) and isinstance(item.get('max_level'), int) and item.get('max_level') >= 1]
        world_entries = preset['world_entries']
        map_levels = {
            f"first_loaded_{item['level']}"
            for item in map_defs
            if isinstance(item.get('level'), str) and item['level'] != 'Credits'
        }
        level_flags = [(name, 'level') for name in dict.fromkeys([*preset['level_flags'], *sorted(map_levels)])]
        if not all((item_names, wing_names, collect_rows, world_entries, level_flags)):
            raise ValueError('解锁配置缺少必要数据')
        if any(not isinstance(name, str) or not name or kind not in ('dummy', 'emote', 'ad_spirit')
               for name, kind in world_entries):
            raise ValueError('星盘解锁类型不匹配')
        if any(not isinstance(name, str) or not name or any(marker in name for marker in
               ('XXDepositing', 'Orbit', 'Credits', 'CandleSpaceEnd')) for name, _ in level_flags):
            raise ValueError('关卡进度标记不匹配')
        return {
            'items': item_names,
            'wings': wing_names,
            'collects': collect_rows,
            'world': world_entries + level_flags,
        }

    def wing_inventory(connection, user_id):
        rows = connection.execute(
            'SELECT name,collected,deposited,deposit_id,last_conversion,collected_at FROM wing_buffs WHERE user_id=? ORDER BY name',
            (user_id,),
        ).fetchall()
        with open(app.config['MAP_DEFS'], encoding='utf-8') as source:
            definitions = json.load(source)['get_map_defs']
        names = {item['name'] for item in definitions
                 if item.get('type') == 'wing_buff' and isinstance(item.get('name'), str) and item['name']}
        existing = {row[0] for row in rows if row[0]}
        deposited = {row[0] for row in rows if row[2]}
        active = {row[0] for row in rows if row[0] and row[1] and not row[2]}
        available = (names | existing) - deposited
        return {
            'count': len(active),
            'maximum': len(available),
            'hash': hashlib.sha256(json.dumps([user_id, [list(row) for row in rows], sorted(names)]).encode()).hexdigest(),
            'active': active,
            'available': available,
            'existing': existing,
        }

    def progress_options(kind, query, page):
        if kind not in ('item', 'world', 'collectible'):
            abort(400)
        needle = query.casefold()
        if kind == 'item':
            with open(app.config['ITEM_CATALOG'], encoding='utf-8') as source:
                catalog = json.load(source)
            rows = [
                {'id': item['name'], 'label': f"{item['name']} · {item.get('type', '物品')} · {item.get('id', '无ID')}", 'max_level': None}
                for item in catalog
                if isinstance(item, dict) and isinstance(item.get('name'), str) and item['name']
                and (not needle or needle in (item['name'] + str(item.get('type', '')) + str(item.get('id', ''))).casefold())
            ]
        elif kind == 'world':
            candidates = unlock_candidates()['world']
            rows = [
                {'id': name, 'label': f'{name} · {unlock_type}', 'unlock_type': unlock_type, 'max_level': None}
                for name, unlock_type in candidates if not needle or needle in name.casefold()
            ]
        else:
            candidates = unlock_candidates()['collects']
            rows = [
                {'id': name, 'label': f'{name} · 最高等级 {max_level}', 'max_level': max_level}
                for name, max_level in candidates if not needle or needle in name.casefold()
            ]
        rows.sort(key=lambda item: (item['label'].casefold(), item['id']))
        total = len(rows)
        start = (page - 1) * 30
        return rows[start:start + 30], total

    def progress_record_hash(kind, progress_id, row):
        return hashlib.sha256(json.dumps([kind, progress_id, list(row) if row else None], ensure_ascii=False).encode('utf-8')).hexdigest()

    @app.context_processor
    def inject_csrf():
        def csrf_token():
            if 'csrf_token' not in session:
                session['csrf_token'] = secrets.token_urlsafe(32)
            return session['csrf_token']
        return {'csrf_token': csrf_token}

    @app.before_request
    def protect_post():
        if request.method == 'POST':
            expected = session.get('csrf_token', '')
            received = request.form.get('csrf_token', '')
            if not expected or not hmac.compare_digest(expected, received):
                abort(400)

    @app.after_request
    def security_headers(response):
        response.headers['Cache-Control'] = 'no-store'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['Referrer-Policy'] = 'no-referrer'
        response.headers['Content-Security-Policy'] = "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
        return response

    @app.template_filter('date_time')
    def date_time(value):
        if value is None or value == '':
            return '暂无'
        try:
            value = int(value)
            if value > 100_000_000_000:
                value //= 1000
            return datetime.fromtimestamp(value).strftime('%Y-%m-%d %H:%M:%S')
        except (ValueError, TypeError, OverflowError, OSError):
            return '暂无'

    @app.errorhandler(sqlite3.Error)
    def database_error(error):
        app.logger.error('读取玩家数据失败: %s', type(error).__name__)
        return '玩家数据库暂时不可用，请稍后重试。', 503

    def login_required(view):
        @functools.wraps(view)
        def wrapped(*args, **kwargs):
            if not session.get('authenticated'):
                return redirect(url_for('login'))
            return view(*args, **kwargs)
        return wrapped

    @app.route('/')
    def index():
        return redirect(url_for('dashboard'))

    @app.route('/admin/login', methods=['GET', 'POST'])
    def login():
        if session.get('authenticated'):
            return redirect(url_for('dashboard'))
        if request.method == 'POST':
            now = time.monotonic()
            address = request.remote_addr or 'unknown'
            with attempts_lock:
                for key in list(attempts):
                    while attempts[key] and attempts[key][0] <= now - 300:
                        attempts[key].popleft()
                    if not attempts[key]:
                        del attempts[key]
                if len(attempts) >= 1000 and address not in attempts:
                    abort(429)
                history = attempts.setdefault(address, deque())
                if len(history) >= 5:
                    abort(429)
                history.append(now)
            username = request.form.get('username', '').strip()
            password = request.form.get('password', '')
            valid_password = check_password_hash(app.config['PASSWORD_HASH'], password)
            if hmac.compare_digest(username.encode('utf-8'), app.config['ADMIN_USER'].encode('utf-8')) and valid_password:
                with attempts_lock:
                    attempts.pop(address, None)
                session.clear()
                session['authenticated'] = True
                session.permanent = True
                return redirect(url_for('dashboard'))
            flash('用户名或密码错误。', 'error')
        return render_template('login.html')

    @app.post('/admin/logout')
    @login_required
    def logout():
        session.clear()
        return redirect(url_for('login'))

    def services():
        result = []
        for name, label, kind in SERVICES:
            try:
                check = subprocess.run(['systemctl', 'is-active', '--quiet', name], capture_output=True, timeout=3)
                active = check.returncode == 0
            except (OSError, subprocess.TimeoutExpired):
                active = False
            result.append({'name': name, 'label': label, 'kind': kind, 'active': active})
        return result

    def maintenance_config():
        path = Path(app.config['BUILD_VERSION_FILE'])
        try:
            config = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            app.logger.exception('读取客户端维护模式配置失败')
            abort(503)
        if not isinstance(config, dict) or not isinstance(config.get('maintenance_mode'), bool) or not isinstance(config.get('maintenance_msg'), str):
            app.logger.error('客户端维护模式配置格式无效')
            abort(503)
        return path, config

    def write_maintenance_config(path, config):
        payload = json.dumps(config, ensure_ascii=False, indent=2).encode('utf-8') + b'\n'
        original = path.read_bytes()
        backup = path.with_name(path.name + '.backup.' + uuid.uuid4().hex)
        fd = os.open(backup, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, 'wb') as output:
            output.write(original)
            output.flush()
            os.fsync(output.fileno())
        fd, temporary = tempfile.mkstemp(prefix='.build-version-', dir=path.parent)
        try:
            os.fchmod(fd, path.stat().st_mode & 0o777)
            with os.fdopen(fd, 'wb') as output:
                output.write(payload)
                output.flush()
                os.fsync(output.fileno())
            os.replace(temporary, path)
            directory_fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
        return original, backup

    @app.route('/admin/service/<name>/restart', methods=['GET', 'POST'])
    @login_required
    def restart_service(name):
        if name not in {service[0] for service in SERVICES}:
            abort(404)
        if request.method == 'GET':
            return render_template('restart.html', name=name)
        try:
            result = subprocess.run(['systemctl', 'restart', name], capture_output=True, timeout=30)
            check = subprocess.run(['systemctl', 'is-active', '--quiet', name], capture_output=True, timeout=5) if result.returncode == 0 else None
            if check is not None and check.returncode == 0:
                app.logger.info('管理员重启服务 %s 成功', name)
                flash('服务已重启并处于运行状态。', 'success')
            else:
                app.logger.error('管理员重启服务 %s 失败', name)
                flash('服务重启失败，请检查服务日志。', 'error')
        except (OSError, subprocess.TimeoutExpired):
            app.logger.exception('管理员重启服务 %s 出错', name)
            flash('服务重启请求出错或超时，请检查服务状态。', 'error')
        return redirect(url_for('dashboard'))

    @app.get('/admin/')
    @login_required
    def dashboard():
        connection = db()
        online_since = int(time.time()) - ONLINE_WINDOW_SECONDS
        user_count = connection.execute('SELECT COUNT(*) FROM users').fetchone()[0]
        online_count = connection.execute(
            'SELECT COUNT(*) FROM player_status WHERE is_online = 1 AND last_seen >= ?',
            (online_since,),
        ).fetchone()[0]
        recent_users = connection.execute(
            'SELECT u.user_id, u.username, u.last_login, '
            'CASE WHEN p.is_online = 1 AND p.last_seen >= ? THEN 1 ELSE 0 END AS is_online '
            'FROM users u LEFT JOIN player_status p ON p.user_id=u.user_id '
            'ORDER BY COALESCE(u.last_login, 0) DESC LIMIT 5',
            (online_since,),
        ).fetchall()
        stat = os.stat(app.config['DATABASE'])
        summary = {
            'user_count': user_count,
            'online_count': online_count,
            'db_size': f'{stat.st_size / 1024 / 1024:.1f} MB',
            'last_update': int(stat.st_mtime),
        }
        _, maintenance = maintenance_config()
        return render_template('dashboard.html', summary=summary, services=services(), recent_users=recent_users,
                               maintenance_mode=maintenance['maintenance_mode'], maintenance_msg=maintenance['maintenance_msg'])

    @app.get('/admin/monitor')
    @login_required
    def monitor_page():
        return render_template('monitor.html')

    @app.get('/admin/api/monitor')
    @login_required
    def monitor_data():
        return jsonify(monitor.snapshot())

    @app.get('/admin/trends')
    @login_required
    def trends_page():
        return render_template('trends.html')

    @app.get('/admin/api/trends')
    @login_required
    def trends_data():
        ranges = {'24h': 24 * 3600, '7d': 7 * 86400, '30d': 30 * 86400}
        selected = request.args.get('range', '24h')
        if selected not in ranges:
            abort(400)
        now = int(time.time())
        rows = db().execute(
            'SELECT sample_at,user_count,online_count,candles_total,wax_total,season_candle_total,prestige_total '
            'FROM admin_metric_samples WHERE sample_at>=? AND sample_at<=? ORDER BY sample_at',
            (now - ranges[selected], now),
        ).fetchall()
        return jsonify({'range': selected, 'sample_interval_seconds': 300,
                        'points': [dict(row) for row in rows]})

    @app.post('/admin/maintenance')
    @login_required
    def maintenance():
        enabled = request.form.get('enabled') == '1'
        message = request.form.get('message', '').replace('\r\n', '\n').replace('\r', '\n').strip()
        if len(message) > 512 or any(ord(char) < 32 and char not in '\n\t' for char in message):
            flash('维护提示最多 512 个字符，且仅允许换行与制表符作为控制字符。', 'error')
            return redirect(url_for('dashboard'))
        path, current = maintenance_config()
        updated = dict(current)
        updated['maintenance_mode'] = enabled
        updated['maintenance_msg'] = message
        if updated == current:
            flash('维护模式配置没有变化。', 'info')
            return redirect(url_for('dashboard'))
        lock_path = path.with_name(path.name + '.lock')
        try:
            with open(lock_path, 'a', encoding='utf-8') as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                current = json.loads(path.read_text(encoding='utf-8'))
                if not isinstance(current, dict) or not isinstance(current.get('maintenance_mode'), bool) or not isinstance(current.get('maintenance_msg'), str):
                    raise ValueError('维护模式配置格式无效')
                updated = dict(current)
                updated['maintenance_mode'] = enabled
                updated['maintenance_msg'] = message
                if updated == current:
                    flash('维护模式配置没有变化。', 'info')
                    return redirect(url_for('dashboard'))
                original, backup = write_maintenance_config(path, updated)
                result = subprocess.run(['systemctl', 'restart', 'sky-xysky'], capture_output=True, timeout=30)
                check = subprocess.run(['systemctl', 'is-active', '--quiet', 'sky-xysky'], capture_output=True, timeout=5) if result.returncode == 0 else None
                if check is None or check.returncode != 0:
                    fd, temporary = tempfile.mkstemp(prefix='.build-version-rollback-', dir=path.parent)
                    try:
                        os.fchmod(fd, path.stat().st_mode & 0o777)
                        with os.fdopen(fd, 'wb') as output:
                            output.write(original)
                            output.flush()
                            os.fsync(output.fileno())
                        os.replace(temporary, path)
                    finally:
                        if os.path.exists(temporary):
                            os.unlink(temporary)
                    subprocess.run(['systemctl', 'restart', 'sky-xysky'], capture_output=True, timeout=30)
                    raise RuntimeError('账号服务重启失败，维护模式配置已恢复。')
        except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired):
            app.logger.exception('更新客户端维护模式失败')
            flash('维护模式保存失败，客户端状态未改变。', 'error')
            return redirect(url_for('dashboard'))
        app.logger.info('管理员更新客户端维护模式 enabled=%s backup=%s', enabled, backup.name)
        flash('维护模式已启用；客户端下次检查版本时会进入维护提示。' if enabled else '维护模式已关闭；客户端下次检查版本时可继续进入游戏。', 'success')
        return redirect(url_for('dashboard'))

    @app.get('/admin/users')
    @login_required
    def users():
        search = request.args.get('search', '').strip()[:120]
        try:
            page = max(1, int(request.args.get('page', '1')))
        except ValueError:
            page = 1
        escaped = search.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
        pattern = f'%{escaped}%'
        where = "WHERE u.user_id LIKE ? ESCAPE '\\' OR COALESCE(u.username, '') LIKE ? ESCAPE '\\'"
        connection = db()
        online_since = int(time.time()) - ONLINE_WINDOW_SECONDS
        total = connection.execute(f'SELECT COUNT(*) FROM users u {where}', (pattern, pattern)).fetchone()[0]
        pages = max(1, math.ceil(total / PAGE_SIZE))
        page = min(page, pages)
        rows = connection.execute(
            'SELECT u.user_id, u.username, u.client_version, u.last_login, '
            'CASE WHEN p.is_online = 1 AND p.last_seen >= ? THEN 1 ELSE 0 END AS is_online, '
            'p.level_id, p.last_seen, c.candles, c.hearts, c.wax '
            'FROM users u LEFT JOIN player_status p ON p.user_id=u.user_id '
            'LEFT JOIN currency c ON c.user_id=u.user_id '
            f'{where} ORDER BY COALESCE(u.last_login, 0) DESC LIMIT ? OFFSET ?',
            (online_since, pattern, pattern, PAGE_SIZE, (page - 1) * PAGE_SIZE),
        ).fetchall()
        return render_template('users.html', users=rows, search=search, page=page, pages=pages, total=total)

    @app.get('/admin/user/<user_id>')
    @login_required
    def user_detail(user_id):
        if len(user_id) > 128:
            abort(404)
        connection = db()
        online_since = int(time.time()) - ONLINE_WINDOW_SECONDS
        user = connection.execute(
            'SELECT u.user_id, u.username, u.email, u.device_name, u.client_version, '
            'u.created_at, u.last_login, '
            'CASE WHEN p.is_online = 1 AND p.last_seen >= ? THEN 1 ELSE 0 END AS is_online, '
            'p.level_id, p.last_seen, c.candles, c.hearts, c.wax, c.season_candle, c.prestige '
            'FROM users u LEFT JOIN player_status p ON p.user_id=u.user_id '
            'LEFT JOIN currency c ON c.user_id=u.user_id WHERE u.user_id=?',
            (online_since, user_id),
        ).fetchone()
        if user is None:
            abort(404)
        wings = wing_inventory(connection, user_id)
        progress_kind = request.args.get('progress_kind', 'item')
        progress_query = request.args.get('progress_query', '').strip()[:120]
        try:
            progress_page = max(1, int(request.args.get('progress_page', '1')))
        except ValueError:
            progress_page = 1
        progress_results = []
        progress_total = 0
        progress_pages = 1
        try:
            progress_options_list, progress_total = progress_options(progress_kind, progress_query, progress_page)
            progress_pages = max(1, math.ceil(progress_total / 30))
            if progress_page > progress_pages:
                progress_page = progress_pages
                progress_options_list, progress_total = progress_options(progress_kind, progress_query, progress_page)
            if progress_options_list:
                table = {'item': 'item_unlocks', 'world': 'world_unlocks', 'collectible': 'collectibles'}[progress_kind]
                key = 'unlock_id' if progress_kind != 'collectible' else 'collectible_id'
                columns = {
                    'item': 'unlock_type,source,ack,dyes,upgrade_count,unlocked_at',
                    'world': 'unlock_type,source,ack,unlocked_at',
                    'collectible': 'used,carrying,level,permanent_level',
                }[progress_kind]
                current_rows = {
                    row[0]: row[1:]
                    for row in connection.execute(f'SELECT {key},{columns} FROM {table} WHERE user_id=?', (user_id,)).fetchall()
                }
                for item in progress_options_list:
                    row = current_rows.get(item['id'])
                    item.update(record_hash=progress_record_hash(progress_kind, item['id'], row),
                                unlocked=bool(row) if progress_kind != 'collectible' else False)
                    if progress_kind == 'collectible':
                        item['level'] = row[2] if row else 0
                        item['permanent_level'] = row[3] if row else 0
                    progress_results.append(item)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            app.logger.exception('读取玩家进度选项失败 user_id=%s', user_id)
            progress_results = []
            flash('进度目录暂时不可用，请检查服务数据文件。', 'error')
        counts = {}
        for key, table in (('unlock_count', 'item_unlocks'), ('collectible_count', 'collectibles'),
                           ('wing_count', 'wing_buffs'), ('friend_count', 'friendships')):
            counts[key] = connection.execute(f'SELECT COUNT(*) FROM {table} WHERE user_id=?', (user_id,)).fetchone()[0]
        infractions = connection.execute(
            "SELECT id, reason, created_at, expires_at FROM infractions WHERE user_id=? "
            "AND access_type='login' AND status='active' AND (expires_at IS NULL OR expires_at>?) ORDER BY created_at DESC",
            (user_id, int(time.time())),
        ).fetchall()
        friends = connection.execute(
            'SELECT f.friend_id, COALESCE(u.username, f.friend_id) AS username, f.custom_name, f.relationship_level, '
            'f.abilities, f.hints, f.given, f.recvd, f.soft_deleted, f.blocked, f.created_at, '
            '(SELECT COUNT(*) FROM free_gifts g WHERE (g.from_user_id=f.user_id AND g.to_user_id=f.friend_id) '
            'OR (g.from_user_id=f.friend_id AND g.to_user_id=f.user_id)) AS gift_count '
            'FROM friendships f LEFT JOIN users u ON u.user_id=f.friend_id WHERE f.user_id=? '
            'ORDER BY f.soft_deleted, f.blocked, f.created_at DESC',
            (user_id,),
        ).fetchall()
        devices = connection.execute(
            'SELECT device_id, device_name, platform, os_version, install_source, created_at FROM devices '
            'WHERE user_id=? ORDER BY created_at DESC',
            (user_id,),
        ).fetchall()
        sessions = connection.execute(
            'SELECT s.session_id, s.device_id, s.created_at, s.expires_at, d.device_name, d.platform '
            'FROM sessions s LEFT JOIN devices d ON d.device_id=s.device_id WHERE s.user_id=? ORDER BY s.created_at DESC',
            (user_id,),
        ).fetchall()
        outfit_row = connection.execute('SELECT outfit_data FROM outfits WHERE user_id=?', (user_id,)).fetchone()
        outfit_raw = outfit_row['outfit_data'] if outfit_row else None
        try:
            outfit = json.loads(outfit_raw) if outfit_raw else None
        except (ValueError, TypeError):
            outfit = None
        slots = ('body', 'wing', 'hair', 'mask', 'neck', 'feet', 'horn', 'face', 'prop', 'hat')
        if not isinstance(outfit, dict) or not all(isinstance(outfit.get(slot), dict) and isinstance(outfit[slot].get('id'), int) for slot in slots):
            outfit = None
        outfit_hash = hashlib.sha256(outfit_raw.encode('utf-8')).hexdigest() if outfit else None
        outfit_height = outfit.get('height') if isinstance(outfit, dict) else None
        height_hash = hashlib.sha256(outfit_raw.encode('utf-8')).hexdigest() if outfit_raw else None
        outfit_scale = outfit.get('scale') if isinstance(outfit, dict) else None
        scale_hash = hashlib.sha256(outfit_raw.encode('utf-8')).hexdigest() if outfit_raw else None
        audit_labels = {
            'currency': '货币修改', 'item_grant': '物品发放', 'unlock_all': '一键补齐进度',
            'outfit': '装扮修改', 'height': '身高修改', 'scale': '体型修改',
            'wings': '光翼修改', 'friendship': '好友关系', 'session_revoke': '会话失效',
            'ban': '登录限制', 'unban': '解除限制', 'mail': '邮件发放', 'magic': '魔法发放',
            'moderation': '内容审核',
        }
        audit_type = request.args.get('audit_type', '')
        if audit_type and audit_type not in audit_labels:
            abort(400)
        try:
            audit_page = max(1, int(request.args.get('audit_page', '1')))
        except ValueError:
            audit_page = 1
        audit_where = 'WHERE user_id=?' + (' AND action=?' if audit_type else '')
        audit_params = (user_id, audit_type) if audit_type else (user_id,)
        audit_count = connection.execute('SELECT COUNT(*) FROM admin_audit_events ' + audit_where, audit_params).fetchone()[0]
        audit_pages = max(1, math.ceil(audit_count / 50))
        audit_page = min(audit_page, audit_pages)
        audit_rows = connection.execute(
            'SELECT event_id,actor,action,summary,details_json,created_at FROM admin_audit_events '
            + audit_where + ' ORDER BY created_at DESC,event_id DESC LIMIT 50 OFFSET ?',
            (*audit_params, (audit_page - 1) * 50),
        ).fetchall()
        timeline = []
        for row in audit_rows:
            event = dict(row)
            try:
                event['details'] = json.loads(event.pop('details_json'))
            except (ValueError, TypeError):
                event['details'] = {}
            timeline.append(event)
        return render_template('user.html', user=user, counts=counts, infractions=infractions, friends=friends, devices=devices,
                               sessions=sessions, outfit=outfit, outfit_hash=outfit_hash, outfit_slots=slots, wings=wings,
                               timeline=timeline, audit_types=tuple(audit_labels), audit_labels=audit_labels,
                               audit_type=audit_type, audit_page=audit_page, audit_pages=audit_pages, audit_count=audit_count,
                               outfit_height=outfit_height, height_hash=height_hash,
                               outfit_scale=outfit_scale, scale_hash=scale_hash,
                               progress_kind=progress_kind, progress_query=progress_query, progress_results=progress_results,
                               progress_page=progress_page, progress_pages=progress_pages, progress_total=progress_total)

    @app.post('/admin/user/<user_id>/progress')
    @login_required
    def update_user_progress(user_id):
        if len(user_id) > 128:
            abort(404)
        kind = request.form.get('progress_kind', '')
        progress_id = request.form.get('progress_id', '').strip()
        action = request.form.get('action', '')
        expected_hash = request.form.get('progress_hash', '')
        if len(progress_id) > 256 or not progress_id or re.fullmatch(r'[0-9a-f]{64}', expected_hash) is None:
            abort(400)
        if kind not in ('item', 'world', 'collectible'):
            abort(400)
        try:
            options, _ = progress_options(kind, progress_id, 1)
            option = next((item for item in options if item['id'] == progress_id), None)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            app.logger.exception('读取进度目录失败')
            abort(503)
        if option is None or action not in ('unlock', 'remove', 'save_collectible') or ((kind == 'collectible') != (action == 'save_collectible')):
            abort(400)
        if kind == 'collectible':
            try:
                level = int(request.form['level'])
                permanent_level = int(request.form['permanent_level'])
            except (KeyError, ValueError):
                abort(400)
            maximum = option['max_level']
            if not 0 <= level <= maximum or not 0 <= permanent_level <= maximum:
                abort(400)
        path = quote(str(Path(app.config['DATABASE']).resolve()), safe='/')
        database = Path(app.config['DATABASE']).resolve()
        table, key = {'item': ('item_unlocks', 'unlock_id'), 'world': ('world_unlocks', 'unlock_id'),
                      'collectible': ('collectibles', 'collectible_id')}[kind]
        columns = {'item': 'unlock_type,source,ack,dyes,upgrade_count,unlocked_at',
                   'world': 'unlock_type,source,ack,unlocked_at',
                   'collectible': 'used,carrying,level,permanent_level'}[kind]
        backup_name = None
        try:
            with closing(sqlite3.connect(f'file:{path}?mode=rw', uri=True, timeout=5)) as writer, writer:
                writer.execute('BEGIN IMMEDIATE')
                if writer.execute('SELECT 1 FROM users WHERE user_id=?', (user_id,)).fetchone() is None:
                    abort(404)
                row = writer.execute(f'SELECT {columns} FROM {table} WHERE user_id=? AND {key}=?', (user_id, progress_id)).fetchone()
                if not hmac.compare_digest(progress_record_hash(kind, progress_id, row), expected_hash):
                    flash('玩家进度已发生变化，请刷新后重试。', 'error')
                    return redirect(url_for('user_detail', user_id=user_id, progress_kind=kind, progress_query=progress_id))
                if kind == 'item':
                    if action == 'unlock':
                        changed = writer.execute("INSERT OR IGNORE INTO item_unlocks(user_id,unlock_id,unlock_type,source,ack) VALUES (?,?,'outfit','admin_panel',1)", (user_id, progress_id)).rowcount
                    else:
                        changed = writer.execute('DELETE FROM item_unlocks WHERE user_id=? AND unlock_id=?', (user_id, progress_id)).rowcount
                elif kind == 'world':
                    if action == 'unlock':
                        changed = writer.execute("INSERT OR IGNORE INTO world_unlocks(user_id,unlock_id,unlock_type,source,ack) VALUES (?,?,?,'status_service',1)", (user_id, progress_id, option['unlock_type'])).rowcount
                    else:
                        changed = writer.execute('DELETE FROM world_unlocks WHERE user_id=? AND unlock_id=?', (user_id, progress_id)).rowcount
                elif row:
                    changed = writer.execute('UPDATE collectibles SET level=?,permanent_level=?,updated_at=? WHERE user_id=? AND collectible_id=?',
                                             (level, permanent_level, int(time.time()), user_id, progress_id)).rowcount
                else:
                    changed = writer.execute('INSERT INTO collectibles(user_id,collectible_id,level,permanent_level,updated_at) VALUES (?,?,?,?,?)',
                                             (user_id, progress_id, level, permanent_level, int(time.time()))).rowcount
                if changed:
                    fd, backup_name = tempfile.mkstemp(prefix='sky-admin-progress-', suffix='.sqlite3', dir=database.parent)
                    os.close(fd)
                    try:
                        with closing(sqlite3.connect(backup_name, timeout=5)) as backup:
                            db().backup(backup)
                            if backup.execute('PRAGMA quick_check').fetchall() != [('ok',)]:
                                raise sqlite3.DatabaseError('玩家进度备份完整性检查失败')
                        os.chmod(backup_name, 0o600)
                    except (OSError, sqlite3.Error):
                        Path(backup_name).unlink(missing_ok=True)
                        raise
                    insert_admin_audit(writer, user_id, app.config['ADMIN_USER'], 'progress', '修改玩家进度',
                                       {'kind': kind, 'progress_id': progress_id, 'action': action,
                                        'level': level if kind == 'collectible' else None,
                                        'permanent_level': permanent_level if kind == 'collectible' else None})
        except (OSError, sqlite3.Error):
            app.logger.exception('管理员修改玩家进度失败 user_id=%s kind=%s', user_id, kind)
            flash('进度保存失败，未提交修改。请检查数据库和备份目录。', 'error')
            return redirect(url_for('user_detail', user_id=user_id, progress_kind=kind, progress_query=progress_id))
        app.logger.info('管理员修改玩家进度 user_id=%s kind=%s progress_id=%s action=%s changed=%d backup=%s',
                        user_id, kind, progress_id, action, changed, backup_name)
        flash('收藏品等级已保存。' if kind == 'collectible' else ('进度项已添加。' if action == 'unlock' and changed else '进度项已移除。' if changed else '玩家进度没有变化。'), 'success')
        return redirect(url_for('user_detail', user_id=user_id, progress_kind=kind, progress_query=progress_id))

    @app.post('/admin/user/<user_id>/height')
    @login_required
    def update_height(user_id):
        if len(user_id) > 128:
            abort(404)
        try:
            raw_height = request.form['height'].strip()
            if len(raw_height) > 64:
                abort(400)
            height = float(raw_height)
        except (KeyError, ValueError):
            abort(400)
        if not math.isfinite(height):
            abort(400)
        expected_hash = request.form.get('height_hash', '')
        if re.fullmatch(r'[0-9a-f]{64}', expected_hash) is None:
            abort(400)
        path = quote(str(Path(app.config['DATABASE']).resolve()), safe='/')
        database = Path(app.config['DATABASE'])
        try:
            with closing(sqlite3.connect(f'file:{path}?mode=rw', uri=True, timeout=5)) as writer, writer:
                writer.execute('BEGIN IMMEDIATE')
                online = writer.execute('SELECT is_online,last_seen FROM player_status WHERE user_id=?', (user_id,)).fetchone()
                if online and online[0] and online[1] >= int(time.time()) - ONLINE_WINDOW_SECONDS:
                    flash('玩家当前在线。请先退出游戏后再修改身高，避免客户端旧外观覆盖后台设置。', 'error')
                    return redirect(url_for('user_detail', user_id=user_id))
                row = writer.execute('SELECT outfit_data FROM outfits WHERE user_id=?', (user_id,)).fetchone()
                if not row or not row[0]:
                    abort(404)
                if not hmac.compare_digest(hashlib.sha256(row[0].encode('utf-8')).hexdigest(), expected_hash):
                    flash('玩家外观数据已发生变化，请刷新后重新填写身高。', 'error')
                    return redirect(url_for('user_detail', user_id=user_id))
                outfit = json.loads(row[0])
                if not isinstance(outfit, dict):
                    abort(400)
                if not isinstance(outfit.get('height'), (int, float)) or isinstance(outfit.get('height'), bool):
                    abort(400)
                refreshversion = outfit.get('refreshversion', 0)
                if not isinstance(refreshversion, int) or isinstance(refreshversion, bool):
                    abort(400)
                outfit['height'] = height
                outfit['refreshversion'] = refreshversion + 1
                fd, backup_name = tempfile.mkstemp(prefix='sky-admin-height-', suffix='.sqlite3', dir=database.parent)
                os.close(fd)
                try:
                    with closing(sqlite3.connect(backup_name, timeout=5)) as backup:
                        db().backup(backup)
                        if backup.execute('PRAGMA quick_check').fetchall() != [('ok',)]:
                            raise sqlite3.DatabaseError('身高修改备份完整性检查失败')
                    os.chmod(backup_name, 0o600)
                    changed = writer.execute(
                        'UPDATE outfits SET outfit_data=?, updated_at=? WHERE user_id=?',
                        (json.dumps(outfit, ensure_ascii=False, allow_nan=False), int(time.time()), user_id),
                    ).rowcount
                    if changed != 1:
                        raise sqlite3.DatabaseError('身高更新目标行数异常')
                    insert_admin_audit(writer, user_id, app.config['ADMIN_USER'], 'height', '管理员修改玩家身高', {'height': height})
                except (OSError, sqlite3.Error, ValueError):
                    Path(backup_name).unlink(missing_ok=True)
                    raise
        except (OSError, sqlite3.Error):
            app.logger.exception('管理员更新玩家身高失败 user_id=%s', user_id)
            flash('身高保存失败，未提交修改。请检查数据库与备份目录后重试。', 'error')
            return redirect(url_for('user_detail', user_id=user_id))
        app.logger.info('管理员更新玩家身高 user_id=%s height=%s backup=%s', user_id, height, Path(backup_name).name)
        flash('身高已保存。客户端读取外观数据后会生效；请重新登录游戏查看。', 'success')
        return redirect(url_for('user_detail', user_id=user_id))

    @app.post('/admin/user/<user_id>/scale')
    @login_required
    def update_scale(user_id):
        if len(user_id) > 128:
            abort(404)
        try:
            raw_scale = request.form['scale'].strip()
            if len(raw_scale) > 64:
                abort(400)
            scale = float(raw_scale)
        except (KeyError, ValueError):
            abort(400)
        if not math.isfinite(scale) or not -0.09 <= scale <= 0.09:
            abort(400)
        expected_hash = request.form.get('scale_hash', '')
        if re.fullmatch(r'[0-9a-f]{64}', expected_hash) is None:
            abort(400)
        path = quote(str(Path(app.config['DATABASE']).resolve()), safe='/')
        database = Path(app.config['DATABASE'])
        try:
            with closing(sqlite3.connect(f'file:{path}?mode=rw', uri=True, timeout=5)) as writer, writer:
                writer.execute('BEGIN IMMEDIATE')
                online = writer.execute('SELECT is_online,last_seen FROM player_status WHERE user_id=?', (user_id,)).fetchone()
                if online and online[0] and online[1] >= int(time.time()) - ONLINE_WINDOW_SECONDS:
                    flash('玩家当前在线。请先退出游戏后再修改体型，避免客户端旧外观覆盖后台设置。', 'error')
                    return redirect(url_for('user_detail', user_id=user_id))
                row = writer.execute('SELECT outfit_data FROM outfits WHERE user_id=?', (user_id,)).fetchone()
                if not row or not row[0]:
                    abort(404)
                if not hmac.compare_digest(hashlib.sha256(row[0].encode('utf-8')).hexdigest(), expected_hash):
                    flash('玩家外观数据已发生变化，请刷新后重新填写体型值。', 'error')
                    return redirect(url_for('user_detail', user_id=user_id))
                outfit = json.loads(row[0])
                if not isinstance(outfit, dict):
                    abort(400)
                if not isinstance(outfit.get('scale'), (int, float)) or isinstance(outfit.get('scale'), bool):
                    abort(400)
                refreshversion = outfit.get('refreshversion', 0)
                if not isinstance(refreshversion, int) or isinstance(refreshversion, bool):
                    abort(400)
                outfit['scale'] = scale
                outfit['refreshversion'] = refreshversion + 1
                fd, backup_name = tempfile.mkstemp(prefix='sky-admin-scale-', suffix='.sqlite3', dir=database.parent)
                os.close(fd)
                try:
                    with closing(sqlite3.connect(backup_name, timeout=5)) as backup:
                        db().backup(backup)
                        if backup.execute('PRAGMA quick_check').fetchall() != [('ok',)]:
                            raise sqlite3.DatabaseError('体型修改备份完整性检查失败')
                    os.chmod(backup_name, 0o600)
                    changed = writer.execute(
                        'UPDATE outfits SET outfit_data=?, updated_at=? WHERE user_id=?',
                        (json.dumps(outfit, ensure_ascii=False, allow_nan=False), int(time.time()), user_id),
                    ).rowcount
                    if changed != 1:
                        raise sqlite3.DatabaseError('体型更新目标行数异常')
                    insert_admin_audit(writer, user_id, app.config['ADMIN_USER'], 'scale', '管理员修改玩家体型', {'scale': scale})
                except (OSError, sqlite3.Error, ValueError):
                    Path(backup_name).unlink(missing_ok=True)
                    raise
        except (OSError, sqlite3.Error):
            app.logger.exception('管理员更新玩家体型失败 user_id=%s', user_id)
            flash('体型保存失败，未提交修改。请检查数据库与备份目录后重试。', 'error')
            return redirect(url_for('user_detail', user_id=user_id))
        app.logger.info('管理员更新玩家体型 user_id=%s scale=%s backup=%s', user_id, scale, Path(backup_name).name)
        flash('体型值已保存；请重新登录游戏查看效果。', 'success')
        return redirect(url_for('user_detail', user_id=user_id))

    @app.post('/admin/user/<user_id>/friend/<friend_id>')
    @login_required
    def update_friend_relationship(user_id, friend_id):
        action = request.form.get('action')
        updates = {
            'block': ('blocked', 1, '已屏蔽好友关系。'),
            'unblock': ('blocked', 0, '已解除好友屏蔽。'),
            'remove': ('soft_deleted', 1, '已移除好友关系。'),
            'restore': ('soft_deleted', 0, '已恢复好友关系。'),
        }
        if len(user_id) > 128 or len(friend_id) > 128 or user_id == friend_id or action not in updates:
            abort(400)
        field, value, message = updates[action]
        path = quote(str(Path(app.config['DATABASE']).resolve()), safe='/')
        with closing(sqlite3.connect(f'file:{path}?mode=rw', uri=True, timeout=3)) as writer, writer:
            writer.execute('BEGIN IMMEDIATE')
            changed = writer.execute(
                f'UPDATE friendships SET {field}=? WHERE (user_id=? AND friend_id=?) OR (user_id=? AND friend_id=?)',
                (value, user_id, friend_id, friend_id, user_id),
            ).rowcount
            if changed:
                for affected_user in dict.fromkeys((user_id, friend_id)):
                    other_user = friend_id if affected_user == user_id else user_id
                    insert_admin_audit(writer, affected_user, app.config['ADMIN_USER'], 'friendship', '管理员修改好友关系',
                                       {'friend_id': other_user, 'change': action})
        if not changed:
            abort(404)
        app.logger.info('管理员更新好友关系 user_id=%s action=%s', user_id, action)
        flash(message, 'success')
        return redirect(url_for('user_detail', user_id=user_id))

    @app.post('/admin/user/<user_id>/session/<session_id>/revoke')
    @login_required
    def revoke_session(user_id, session_id):
        if len(user_id) > 128 or len(session_id) > 128:
            abort(404)
        path = quote(str(Path(app.config['DATABASE']).resolve()), safe='/')
        with closing(sqlite3.connect(f'file:{path}?mode=rw', uri=True, timeout=3)) as writer, writer:
            writer.execute('BEGIN IMMEDIATE')
            changed = writer.execute('DELETE FROM sessions WHERE user_id=? AND session_id=?', (user_id, session_id)).rowcount
            if changed:
                insert_admin_audit(writer, user_id, app.config['ADMIN_USER'], 'session_revoke', '管理员使玩家会话失效')
        if not changed:
            abort(404)
        app.logger.info('管理员失效玩家会话 user_id=%s', user_id)
        flash('会话已失效，玩家下次请求需要重新登录。', 'success')
        return redirect(url_for('user_detail', user_id=user_id))

    @app.post('/admin/user/<user_id>/sessions/revoke')
    @login_required
    def revoke_all_sessions(user_id):
        if len(user_id) > 128:
            abort(404)
        path = quote(str(Path(app.config['DATABASE']).resolve()), safe='/')
        with closing(sqlite3.connect(f'file:{path}?mode=rw', uri=True, timeout=3)) as writer, writer:
            writer.execute('BEGIN IMMEDIATE')
            if writer.execute('SELECT 1 FROM users WHERE user_id=?', (user_id,)).fetchone() is None:
                abort(404)
            count = writer.execute('DELETE FROM sessions WHERE user_id=?', (user_id,)).rowcount
            if count:
                insert_admin_audit(writer, user_id, app.config['ADMIN_USER'], 'session_revoke', '管理员使全部玩家会话失效', {'count': count})
        app.logger.info('管理员失效全部玩家会话 user_id=%s count=%d', user_id, count)
        flash(f'已失效 {count} 个会话。', 'success')
        return redirect(url_for('user_detail', user_id=user_id))

    @app.get('/admin/seasons')
    @login_required
    def seasons():
        files = sorted(Path(app.config['EVENT_DIR']).glob('*.y*ml'))
        collection_rows = []
        main_seasons = []
        versions = {}
        selected_source = request.args.get('source', Path(app.config['SEASON_FILE']).name)
        for path in files:
            if path.name != selected_source:
                continue
            try:
                text = path.read_text(encoding='utf-8')
                versions[path.name] = hashlib.sha256(text.encode('utf-8')).hexdigest()
                collection_rows = season_editor.collections(text)
                if path.name == Path(app.config['SEASON_FILE']).name:
                    main_seasons = season_editor.main_windows(text)
            except (OSError, ValueError):
                app.logger.exception('读取事件配置失败 file=%s', path.name)
                flash(f'无法解析 {path.name}，请检查配置。', 'error')
        now = datetime.now(timezone.utc)
        for item in main_seasons:
            item['active'] = item['enabled'] is not False and item['collection_enabled'] and item['task_collection_enabled'] is not False and item['start'] <= now < item['end']
        try:
            status = subprocess.run(['systemctl', 'show', 'sky-xysky', '-p', 'ActiveEnterTimestamp', '--value'], capture_output=True, text=True, timeout=3, check=True).stdout.strip()
            started = datetime.strptime(status, '%a %Y-%m-%d %H:%M:%S %Z').replace(tzinfo=timezone(timedelta(hours=8))).timestamp()
            pending_restart = any(path.name in versions and path.stat().st_mtime > started for path in files)
        except (ValueError, OSError, subprocess.SubprocessError):
            pending_restart = True
        if selected_source not in {path.name for path in files}:
            abort(404)
        return render_template('seasons.html', event_files=[path.name for path in files], selected_source=selected_source,
                               collections=collection_rows, main_seasons=main_seasons, pending_restart=pending_restart,
                               config_hash=versions.get(selected_source), can_manage_main=selected_source == Path(app.config['SEASON_FILE']).name,
                               season_names=SEASON_NAMES)

    @app.post('/admin/seasons/preview')
    @login_required
    def season_preview():
        source = request.form.get('source', Path(app.config['SEASON_FILE']).name)
        path = (Path(app.config['EVENT_DIR']) / source).resolve()
        if Path(source).name != source or not path.is_file() or path.parent != Path(app.config['EVENT_DIR']).resolve():
            abort(404)
        try:
            text = path.read_text(encoding='utf-8')
            digest = hashlib.sha256(text.encode()).hexdigest()
            if not hmac.compare_digest(digest, request.form.get('config_hash', '')):
                flash('配置已变化，请刷新后重试。', 'error')
                return redirect(url_for('seasons'))
            params = {key: request.form.get(key, '') for key in ('action', 'selected', 'start', 'end', 'collection', 'enabled')}
            changed = season_editor.apply(text, **params)
            diff = ''.join(difflib.unified_diff(text.splitlines(keepends=True), changed.splitlines(keepends=True), fromfile='当前配置', tofile='拟保存配置'))
            params['source'] = source
            return render_template('season_preview.html', diff=diff, params=params, config_hash=digest)
        except (OSError, ValueError) as exc:
            flash(str(exc), 'error')
            return redirect(url_for('seasons'))

    @app.post('/admin/seasons/save')
    @login_required
    def season_save():
        source = request.form.get('source', Path(app.config['SEASON_FILE']).name)
        path = (Path(app.config['EVENT_DIR']) / source).resolve()
        if Path(source).name != source or not path.is_file() or path.parent != Path(app.config['EVENT_DIR']).resolve():
            abort(404)
        params = {key: request.form.get(key, '') for key in ('action', 'selected', 'start', 'end', 'collection', 'enabled')}
        try:
            with open(str(path) + '.lock', 'a', encoding='utf-8') as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                text = path.read_text(encoding='utf-8')
                if not hmac.compare_digest(hashlib.sha256(text.encode()).hexdigest(), request.form.get('config_hash', '')):
                    flash('配置已变化，请重新预览。', 'error')
                    return redirect(url_for('seasons'))
                updated = season_editor.apply(text, **params)
                if updated == text:
                    flash('配置没有变化。')
                    return redirect(url_for('seasons'))
                backup = path.parent / (path.name + '.backup.' + uuid.uuid4().hex)
                fd = os.open(backup, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                with os.fdopen(fd, 'w', encoding='utf-8') as output:
                    output.write(text)
                    output.flush()
                    os.fsync(output.fileno())
                fd, temp = tempfile.mkstemp(prefix='.season-', dir=path.parent)
                try:
                    os.fchmod(fd, path.stat().st_mode & 0o777)
                    with os.fdopen(fd, 'w', encoding='utf-8') as output:
                        output.write(updated)
                        output.flush()
                        os.fsync(output.fileno())
                    os.replace(temp, path)
                finally:
                    if os.path.exists(temp):
                        os.unlink(temp)
            restart_ok = False
            try:
                result = subprocess.run(['systemctl', 'restart', 'sky-xysky'], capture_output=True, timeout=190)
                check = subprocess.run(['systemctl', 'is-active', '--quiet', 'sky-xysky'], capture_output=True, timeout=5) if result.returncode == 0 else None
                restart_ok = check is not None and check.returncode == 0
            except (OSError, subprocess.TimeoutExpired):
                app.logger.exception('季节配置已保存，但账号服务重载出错')
            app.logger.info('管理员修改季节排期 action=%s selected=%s backup=%s restart_ok=%s', params['action'], params['selected'], backup.name, restart_ok)
            if restart_ok:
                flash('配置已保存并备份，账号服务已重启并加载新季节。', 'success')
            else:
                flash('配置已保存并备份，但账号服务重启失败，客户端仍使用旧季节。', 'error')
        except (OSError, ValueError) as exc:
            app.logger.error('季节配置保存失败: %s', type(exc).__name__)
            flash('季节配置保存失败，请检查配置及权限。', 'error')
        return redirect(url_for('seasons'))

    @app.route('/admin/items', methods=['GET', 'POST'])
    @login_required
    def items():
        try:
            with open(app.config['ITEM_CATALOG'], encoding='utf-8') as f:
                catalog = json.load(f)
        except (OSError, ValueError):
            return '物品目录暂时不可用。', 503
        if request.method == 'POST' and request.form.get('action') == 'new_player_bundle':
            enabled_value = request.form.get('enabled')
            if enabled_value not in (None, '1'):
                abort(400)
            enabled = enabled_value == '1'
            try:
                candidates = unlock_candidates()
                by_name = {item.get('name'): item for item in catalog if isinstance(item, dict)}
                if enabled and (by_name.get('CharSkyKid_Hair_AP05Director_01', {}).get('id') != WHITEBIRD_HAIR_ID
                                or by_name.get('CharSkyKid_Mask_AP05Musician_01', {}).get('id') != WHITEBIRD_MASK_ID):
                    raise ValueError('白鸟毕业装扮与当前客户端物品目录不匹配')
                path = Path(app.config['DATABASE']).resolve().as_uri()
                with closing(sqlite3.connect(f'{path}?mode=rw', uri=True, timeout=5)) as writer, writer:
                    writer.execute('BEGIN IMMEDIATE')
                    for table in ('items', 'world', 'wings', 'collectibles'):
                        writer.execute(f'DELETE FROM new_player_bundle_{table}')
                    writer.executemany('INSERT INTO new_player_bundle_items(unlock_id) VALUES (?)', ((name,) for name in candidates['items']))
                    writer.executemany('INSERT INTO new_player_bundle_world(unlock_id,unlock_type) VALUES (?,?)', dict.fromkeys(tuple(row) for row in candidates['world']))
                    writer.executemany('INSERT INTO new_player_bundle_wings(name) VALUES (?)', ((name,) for name in candidates['wings']))
                    writer.executemany('INSERT INTO new_player_bundle_collectibles(collectible_id,max_level) VALUES (?,?)', candidates['collects'])
                    writer.execute('UPDATE new_player_bundle_settings SET enabled=? WHERE id=1', (int(enabled),))
            except (OSError, ValueError, KeyError, TypeError, AttributeError, sqlite3.Error):
                app.logger.exception('保存新注册玩家满级白鸟套开关失败')
                flash('保存失败：检查数据库及白鸟毕业装扮目录。', 'error')
                return redirect(url_for('items'))
            app.logger.info('管理员修改新注册玩家满级白鸟套开关 enabled=%s', enabled)
            flash('新注册玩家满级白鸟套已开启。' if enabled else '新注册玩家满级白鸟套已关闭。', 'success')
            return redirect(url_for('items'))
        if request.method == 'POST':
            user_id = request.form.get('user_id', '').strip()
            item_name = request.form.get('item', '').strip()
            selected = next((item for item in catalog if item.get('name') == item_name), None)
            if len(user_id) > 128 or selected is None:
                abort(400)
            path = quote(str(Path(app.config['DATABASE']).resolve()), safe='/')
            with closing(sqlite3.connect(f'file:{path}?mode=rw', uri=True, timeout=3)) as writer, writer:
                writer.execute('BEGIN IMMEDIATE')
                if writer.execute('SELECT 1 FROM users WHERE user_id=?', (user_id,)).fetchone() is None:
                    flash('玩家不存在。', 'error')
                    return redirect(url_for('items'))
                changed = writer.execute(
                    "INSERT OR IGNORE INTO item_unlocks(user_id, unlock_id, unlock_type, source, ack) VALUES (?, ?, 'outfit', 'admin_panel', 1)",
                    (user_id, item_name),
                ).rowcount
                if changed:
                    insert_admin_audit(writer, user_id, app.config['ADMIN_USER'], 'item_grant', '管理员发放装扮', {'item': item_name})
            app.logger.info('管理员发放装扮 user_id=%s item=%s inserted=%d', user_id, item_name, changed)
            flash('装扮解锁记录已添加。' if changed else '玩家已有该解锁记录。', 'success')
            return redirect(url_for('items'))
        query = request.args.get('search', '').strip()[:120]
        rows = [item for item in catalog if query and query.casefold() in (str(item.get('name', '')) + str(item.get('id', ''))).casefold()][:100]
        bundle_enabled = db().execute('SELECT enabled FROM new_player_bundle_settings WHERE id=1').fetchone()[0]
        return render_template('items.html', items=rows, search=query, user_id=request.args.get('user_id', '')[:128], bundle_enabled=bool(bundle_enabled))

    @app.post('/admin/user/<user_id>/apply_unlocks')
    @login_required
    def apply_unlocks(user_id):
        if len(user_id) > 128:
            abort(404)
        if request.form.get('confirm') != 'yes':
            flash('请先勾选确认，再执行一键解锁。', 'error')
            return redirect(url_for('user_detail', user_id=user_id))
        try:
            candidates = unlock_candidates()
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            app.logger.exception('读取解锁配置失败')
            flash('解锁配置暂时不可用，请检查数据文件。', 'error')
            return redirect(url_for('user_detail', user_id=user_id))
        now = int(time.time())
        database = Path(app.config['DATABASE']).resolve()
        path = database.as_uri()
        backup_name = None
        try:
            with closing(sqlite3.connect(f'{path}?mode=rw', uri=True, timeout=5)) as writer, writer:
                # 保留写锁，但避免未提交页溢写阻塞独立只读连接备份原始快照。
                writer.execute('PRAGMA cache_spill=OFF')
                writer.execute('BEGIN IMMEDIATE')
                if writer.execute('SELECT 1 FROM users WHERE user_id=?', (user_id,)).fetchone() is None:
                    abort(404)
                changed = writer.executemany(
                    "INSERT INTO item_unlocks(user_id,unlock_id,unlock_type,source,ack,unlocked_at) VALUES (?,?,'outfit','spirit_unlock',1,?) "
                    'ON CONFLICT(user_id,unlock_id) DO NOTHING',
                    ((user_id, name, now) for name in candidates['items']),
                ).rowcount
                changed += writer.executemany(
                    "INSERT INTO world_unlocks(user_id,unlock_id,unlock_type,source,ack,unlocked_at) VALUES (?,?,?,'status_service',1,?) "
                    'ON CONFLICT(user_id,unlock_id) DO NOTHING',
                    ((user_id, name, kind, now) for name, kind in candidates['world']),
                ).rowcount
                changed += writer.executemany(
                    'INSERT INTO wing_buffs(user_id,name,collected,deposited,deposit_id,last_conversion,collected_at) VALUES (?,?,1,0,0,?,?) '
                    'ON CONFLICT(user_id,name) DO NOTHING',
                    ((user_id, name, now, now) for name in candidates['wings']),
                ).rowcount
                changed += writer.executemany(
                    'INSERT INTO collectibles(user_id,collectible_id,used,carrying,level,permanent_level,updated_at) VALUES (?,?,0,0,?,?,?) '
                    'ON CONFLICT(user_id,collectible_id) DO UPDATE SET '
                    'level=MAX(COALESCE(collectibles.level,0),excluded.level), '
                    'permanent_level=MAX(COALESCE(collectibles.permanent_level,0),excluded.permanent_level) '
                    'WHERE COALESCE(collectibles.level,0)<excluded.level '
                    'OR COALESCE(collectibles.permanent_level,0)<excluded.permanent_level',
                    ((user_id, name, level, level, now) for name, level in candidates['collects']),
                ).rowcount
                if not changed:
                    writer.rollback()
                else:
                    fd, backup_name = tempfile.mkstemp(prefix='sky-admin-unlock-', suffix='.sqlite3', dir=database.parent)
                    os.close(fd)
                    try:
                        with closing(sqlite3.connect(backup_name, timeout=5)) as backup:
                            db().backup(backup)
                            if backup.execute('PRAGMA quick_check').fetchall() != [('ok',)]:
                                raise sqlite3.DatabaseError('解锁备份完整性检查失败')
                    except (OSError, sqlite3.Error):
                        Path(backup_name).unlink(missing_ok=True)
                        raise
                    insert_admin_audit(writer, user_id, app.config['ADMIN_USER'], 'unlock_all', '管理员补齐玩家进度', {'changed': changed})
        except (OSError, sqlite3.Error):
            app.logger.exception('管理员一键解锁物品进度失败 user_id=%s', user_id)
            flash('一键解锁失败，未提交修改。请检查数据库和备份目录后重试。', 'error')
            return redirect(url_for('user_detail', user_id=user_id))
        app.logger.info('管理员一键解锁物品进度 user_id=%s changed=%d backup=%s', user_id, changed, backup_name)
        if changed:
            flash(f'物品进度已写入，共补齐或提升 {changed} 条记录。请重新登录游戏查看。', 'success')
        else:
            flash('当前玩家已拥有预设中的进度，无需重复解锁。', 'success')
        return redirect(url_for('user_detail', user_id=user_id))

    @app.post('/admin/user/<user_id>/outfit')
    @login_required
    def update_outfit(user_id):
        slots = ('body', 'wing', 'hair', 'mask', 'neck', 'feet', 'horn', 'face', 'prop', 'hat')
        if len(user_id) > 128:
            abort(404)
        try:
            ids = {slot: int(request.form[slot]) for slot in slots}
            with open(app.config['ITEM_CATALOG'], encoding='utf-8') as f:
                catalog = json.load(f)
        except (KeyError, ValueError, OSError):
            abort(400)
        allowed = {(item['type'], item['id']) for item in catalog if isinstance(item, dict) and 'type' in item and 'id' in item}
        if any((slot, value) not in allowed for slot, value in ids.items()):
            flash('装扮 ID 与对应槽位不匹配，请使用当前版本物品目录中的 ID。', 'error')
            return redirect(url_for('user_detail', user_id=user_id))
        path = quote(str(Path(app.config['DATABASE']).resolve()), safe='/')
        with closing(sqlite3.connect(f'file:{path}?mode=rw', uri=True, timeout=3)) as writer, writer:
            writer.execute('BEGIN IMMEDIATE')
            row = writer.execute('SELECT outfit_data FROM outfits WHERE user_id=?', (user_id,)).fetchone()
            if not row or not row[0]:
                abort(404)
            if not hmac.compare_digest(hashlib.sha256(row[0].encode('utf-8')).hexdigest(), request.form.get('outfit_hash', '')):
                flash('玩家装扮已发生变化，请刷新后重新填写。', 'error')
                return redirect(url_for('user_detail', user_id=user_id))
            outfit = json.loads(row[0])
            if not isinstance(outfit, dict) or not all(isinstance(outfit.get(slot), dict) for slot in slots):
                abort(400)
            for slot, value in ids.items():
                outfit[slot]['id'] = value
            writer.execute('UPDATE outfits SET outfit_data=?, updated_at=? WHERE user_id=?', (json.dumps(outfit, ensure_ascii=False), int(time.time()), user_id))
            insert_admin_audit(writer, user_id, app.config['ADMIN_USER'], 'outfit', '管理员修改玩家装扮')
        app.logger.info('管理员更新玩家装扮 user_id=%s', user_id)
        flash('装扮已写入；请重新登录确认，物品拥有状态不会自动变更。', 'success')
        return redirect(url_for('user_detail', user_id=user_id))

    @app.post('/admin/user/<user_id>/wings')
    @login_required
    def update_wings(user_id):
        if len(user_id) > 128:
            abort(404)
        try:
            count = int(request.form['wing_count'])
        except (KeyError, ValueError):
            abort(400)
        expected_hash = request.form.get('wing_hash', '')
        if count < 0 or re.fullmatch(r'[0-9a-f]{64}', expected_hash) is None:
            abort(400)
        path = Path(app.config['DATABASE']).resolve().as_uri()
        with closing(sqlite3.connect(f'{path}?mode=rw', uri=True, timeout=5)) as writer, writer:
            writer.execute('BEGIN IMMEDIATE')
            if writer.execute('SELECT 1 FROM users WHERE user_id=?', (user_id,)).fetchone() is None:
                abort(404)
            wings = wing_inventory(writer, user_id)
            if not hmac.compare_digest(wings['hash'], expected_hash):
                flash('玩家光翼已发生变化，请刷新后重新填写。', 'error')
                return redirect(url_for('user_detail', user_id=user_id))
            if count > wings['maximum']:
                flash(f"光翼数量须在 0 至 {wings['maximum']} 之间。", 'error')
                return redirect(url_for('user_detail', user_id=user_id))
            current = wings['count']
            if count < current:
                names = sorted(wings['active'], key=lambda name: (name.startswith('s_'), name))[:current - count]
                writer.executemany('UPDATE wing_buffs SET collected=0 WHERE user_id=? AND name=?',
                                   ((user_id, name) for name in names))
            elif count > current:
                names = sorted(wings['available'] - wings['active'],
                               key=lambda name: (name not in wings['existing'], name))[:count - current]
                now = int(time.time())
                writer.executemany(
                    'INSERT INTO wing_buffs(user_id,name,collected,deposited,deposit_id,last_conversion,collected_at) '
                    'VALUES (?,?,1,0,0,?,?) ON CONFLICT(user_id,name) DO UPDATE SET collected=1,collected_at=excluded.collected_at',
                    ((user_id, name, now, now) for name in names),
                )
            if count != current:
                insert_admin_audit(writer, user_id, app.config['ADMIN_USER'], 'wings', '管理员修改玩家光翼数量',
                                   {'previous': current, 'current': count})
        app.logger.info('管理员更新玩家光翼 user_id=%s previous=%d current=%d', user_id, current, count)
        flash(f'光翼数量已保存为 {count}。请退出游戏后重新登录查看；若游戏仍显示旧值，请刷新账号服务缓存。', 'success')
        return redirect(url_for('user_detail', user_id=user_id))

    @app.post('/admin/user/<user_id>/currency')
    @login_required
    def update_currency(user_id):
        fields = ('candles', 'hearts', 'wax', 'season_candle', 'prestige')
        if len(user_id) > 128:
            abort(404)
        try:
            values = [int(request.form[field]) for field in fields]
            previous = [int(request.form['old_' + field]) for field in fields]
        except (KeyError, ValueError):
            abort(400)
        if any(value < 0 or value > 2_147_483_647 for value in values + previous):
            abort(400)
        path = quote(str(Path(app.config['DATABASE']).resolve()), safe='/')
        with closing(sqlite3.connect(f'file:{path}?mode=rw', uri=True, timeout=3)) as writer, writer:
            writer.execute('BEGIN IMMEDIATE')
            row = writer.execute('SELECT candles, hearts, wax, season_candle, prestige FROM currency WHERE user_id=?', (user_id,)).fetchone()
            if row is None:
                abort(404)
            if list(row) != previous:
                flash('玩家货币已发生变化，请刷新后重新填写。', 'error')
                return redirect(url_for('user_detail', user_id=user_id))
            writer.execute('UPDATE currency SET candles=?, hearts=?, wax=?, season_candle=?, prestige=?, updated_at=? WHERE user_id=?',
                           (*values, int(time.time()), user_id))
            if values != previous:
                insert_admin_audit(writer, user_id, app.config['ADMIN_USER'], 'currency', '管理员修改玩家货币',
                                   {field: [before, after] for field, before, after in zip(fields, previous, values) if before != after})
        app.logger.info('管理员更新玩家货币 user_id=%s', user_id)
        flash('货币已写入数据库。游戏服务缓存可能保留旧值，服务重启后才能确认生效。', 'success')
        return redirect(url_for('user_detail', user_id=user_id))

    @app.post('/admin/user/<user_id>/ban')
    @login_required
    def ban_user(user_id):
        reason = request.form.get('reason', '').strip()
        try:
            hours = int(request.form.get('hours', '0'))
        except ValueError:
            hours = 0
        if len(user_id) > 128 or not reason or len(reason) > 200 or not 1 <= hours <= 8760:
            abort(400)
        path = quote(str(Path(app.config['DATABASE']).resolve()), safe='/')
        with closing(sqlite3.connect(f'file:{path}?mode=rw', uri=True, timeout=3)) as writer, writer:
            writer.execute('BEGIN IMMEDIATE')
            if writer.execute('SELECT 1 FROM users WHERE user_id=?', (user_id,)).fetchone() is None:
                abort(404)
            writer.execute(
                "INSERT INTO infractions (user_id, infraction_type, reason, status, expires_at, access_type, client_reason, total_points) "
                "VALUES (?, 'ban', ?, 'active', ?, 'login', ?, 0)",
                (user_id, reason, int(time.time()) + hours * 3600, reason),
            )
            insert_admin_audit(writer, user_id, app.config['ADMIN_USER'], 'ban', '管理员设置登录限制', {'duration_hours': hours})
        app.logger.info('管理员设置登录限制 user_id=%s duration_hours=%d', user_id, hours)
        flash('登录限制已写入；现有连接是否立即断开取决于游戏服务。', 'success')
        return redirect(url_for('user_detail', user_id=user_id))

    @app.post('/admin/user/<user_id>/unban/<int:infraction_id>')
    @login_required
    def unban_user(user_id, infraction_id):
        if len(user_id) > 128:
            abort(404)
        path = quote(str(Path(app.config['DATABASE']).resolve()), safe='/')
        with closing(sqlite3.connect(f'file:{path}?mode=rw', uri=True, timeout=3)) as writer, writer:
            writer.execute('BEGIN IMMEDIATE')
            changed = writer.execute(
                "UPDATE infractions SET status='revoked' WHERE id=? AND user_id=? AND access_type='login' AND status='active'",
                (infraction_id, user_id),
            ).rowcount
            if changed:
                insert_admin_audit(writer, user_id, app.config['ADMIN_USER'], 'unban', '管理员解除登录限制', {'infraction_id': infraction_id})
        if not changed:
            abort(404)
        app.logger.info('管理员解除登录限制 user_id=%s infraction_id=%d', user_id, infraction_id)
        flash('登录限制已解除；如客户端仍被限制，请重新登录。', 'success')
        return redirect(url_for('user_detail', user_id=user_id))

    magic_broadcast_signer = URLSafeTimedSerializer(app.secret_key, salt='xysky-magic-mail-preview')

    def magic_catalog():
        with open(app.config['CONSUMABLE_DEFS'], encoding='utf-8') as source:
            definitions = json.load(source)['get_consumable_defs']
        spells = [item for item in definitions if isinstance(item, dict)
                  and item.get('category') == 'spell' and type(item.get('id')) is int
                  and isinstance(item.get('name'), str) and item['name']]
        if not spells:
            raise ValueError('魔法道具定义为空')
        with open(app.config['LOCALIZABLE_STRINGS'], encoding='utf-8') as source:
            text = source.read()
        localized = {
            key: json.loads('"' + value + '"')
            for key, value in re.findall(r'^\s*"consumable_name_([^" ]+)"\s*=\s*"((?:\\.|[^"\\])*)";', text, re.M)
        }
        fallback = {
            'hairtint_amaranthpink': '苋红粉染发剂', 'hairtint_aquamarine': '海蓝染发剂',
            'hairtint_black': '黑色染发剂', 'hairtint_blue': '淡蓝染发剂', 'hairtint_cerulean': '天蓝染发剂',
            'hairtint_cyan': '青色染发剂', 'hairtint_green': '绿色染发剂', 'hairtint_magenta': '桃红染发剂',
            'hairtint_mayablue': '玛雅蓝染发剂', 'hairtint_orange': '橙色染发剂', 'hairtint_pink': '粉色染发剂',
            'hairtint_psblue': 'PS蓝染发剂', 'hairtint_purple': '紫色染发剂', 'hairtint_red': '红色染发剂',
            'hairtint_slate': '石板灰染发剂', 'hairtint_softgreen': '柔绿色染发剂',
            'hairtint_softorange': '柔橙色染发剂', 'hairtint_softred': '柔红色染发剂',
            'hairtint_twitchroyal': 'Twitch皇家紫染发剂', 'hairtint_yellow': '黄色染发剂',
            'message_sunflower': '向日葵留言纸船', 'message_vgflower': 'Vgflower留言纸船',
            'personality_message_boat': '个性留言纸船', 'trail_psblue': 'PS蓝尾迹', 'trail_pscircle': 'PS圆形尾迹',
            'trail_pscross': 'PS十字尾迹', 'trail_pssquare': 'PS方形尾迹', 'trail_pstriangle': 'PS三角尾迹',
            'trail_twitchroyal': 'Twitch皇家紫尾迹', 'trail_twitchtgc': 'Twitch TGC蓝尾迹'
        }
        for item in spells:
            item['display_name'] = localized.get(item['name'], fallback.get(item['name'], item['name']))
        return spells

    @app.route('/admin/magic', methods=['GET', 'POST'])
    @login_required
    def magic_mail():
        try:
            spells = magic_catalog()
        except (OSError, ValueError, KeyError, TypeError):
            app.logger.exception('读取魔法道具定义失败')
            abort(503)
        spell_by_id = {str(item['id']): item for item in spells}
        if request.method == 'GET':
            return render_template('magic.html', spells=spells, count=db().execute('SELECT COUNT(*) FROM users').fetchone()[0],
                                   subject='', body='', days=30, quantity=1)

        action = request.form.get('action')
        if action not in ('send_one', 'preview_all', 'send_all'):
            abort(400)
        spell = spell_by_id.get(request.form.get('spell_id', ''))
        subject = request.form.get('subject', '').strip()
        body = request.form.get('body', '').replace('\r\n', '\n').replace('\r', '\n').strip()
        recipient = request.form.get('recipient', '').strip()
        try:
            quantity = int(request.form.get('quantity', ''))
            days = int(request.form.get('days', ''))
        except ValueError:
            quantity = days = 0
        valid = (spell is not None and 1 <= quantity <= 999 and 1 <= days <= 365
                 and bool(subject) and len(subject) <= 120 and bool(body) and len(body) <= 4000)
        if action == 'send_one':
            valid = valid and bool(recipient) and len(recipient) <= 128
        if not valid:
            if action == 'send_all':
                abort(400)
            flash('请填写有效的收件人、魔法道具、数量、标题、正文和有效期。', 'error')
            return render_template('magic.html', spells=spells,
                                   count=db().execute('SELECT COUNT(*) FROM users').fetchone()[0],
                                   subject=subject, body=body, days=days or request.form.get('days', ''),
                                   quantity=quantity or request.form.get('quantity', 1), recipient=recipient), 400
        if action == 'preview_all':
            recipient = ''

        path = quote(str(Path(app.config['DATABASE']).resolve()), safe='/')
        now = int(time.time())
        expires_at = now + days * 86400
        content = hashlib.sha256(json.dumps([session['csrf_token'], recipient, spell['id'], quantity,
                                             subject, body, days], ensure_ascii=False).encode()).hexdigest()

        if action == 'send_one':
            with closing(sqlite3.connect(f'file:{path}?mode=rw', uri=True, timeout=3)) as writer, writer:
                writer.execute('BEGIN IMMEDIATE')
                if writer.execute('SELECT 1 FROM users WHERE user_id=?', (recipient,)).fetchone() is None:
                    flash('找不到该玩家，邮件未发送。', 'error')
                    return redirect(url_for('magic_mail'))
                writer.execute(
                    'INSERT INTO consumables (user_id, consumable_id, quantity, cooldown_until, updated_at) '
                    'VALUES (?, ?, ?, 0, ?) ON CONFLICT(user_id, consumable_id) DO UPDATE SET '
                    'quantity=consumables.quantity + excluded.quantity, updated_at=excluded.updated_at',
                    (recipient, spell['id'], quantity, now),
                )
                writer.execute(
                    'INSERT INTO messages (message_id, to_user_id, from_user_id, message_type, subject, body, '
                    "attachments, properties, sent_at, expires_at) VALUES (?, ?, 'system', 'update', ?, ?, '[]', '{}', ?, ?)",
                    (str(uuid.uuid4()), recipient, subject, body, now, expires_at),
                )
                insert_admin_audit(writer, recipient, app.config['ADMIN_USER'], 'magic', '管理员发放魔法',
                                   {'spell_id': spell['id'], 'quantity': quantity})
            app.logger.info('管理员直接发放魔法并发送通知 user_id=%s spell_id=%d quantity=%d', recipient, spell['id'], quantity)
            flash(f'已向玩家 {recipient} 发放 {spell["name"]} × {quantity}，并发送通知邮件。', 'success')
            return redirect(url_for('magic_mail'))

        if action == 'preview_all':
            recipients, roster = broadcast_recipients(db())
            if not recipients:
                flash('当前没有收件人，无法预览发送。', 'error')
                return render_template('magic.html', spells=spells, count=0, subject=subject, body=body,
                                       days=days, quantity=quantity, selected_spell=spell['id']), 409
            preview = magic_broadcast_signer.dumps([str(uuid.uuid4()), content, roster])
            return render_template('magic.html', spells=spells, count=len(recipients), subject=subject, body=body,
                                   days=days, quantity=quantity, selected_spell=spell['id'], preview=preview)

        try:
            batch_id, expected_content, expected_roster = magic_broadcast_signer.loads(
                request.form.get('preview', ''), max_age=900)
        except BadSignature:
            flash('预览无效或已过期，请重新预览。', 'error')
            return redirect(url_for('magic_mail'))
        if not hmac.compare_digest(content, expected_content):
            abort(400)
        batch = uuid.UUID(batch_id)
        with closing(sqlite3.connect(f'file:{path}?mode=rw', uri=True, timeout=3)) as writer, writer:
            writer.execute('BEGIN IMMEDIATE')
            recipients, roster = broadcast_recipients(writer)
            if roster != expected_roster or not recipients:
                flash('收件名单已变化或没有收件人，请重新预览。', 'error')
                return render_template('magic.html', spells=spells, count=len(recipients), subject=subject,
                                       body=body, days=days, quantity=quantity, selected_spell=spell['id']), 409
            delivered = 0
            for user_id in recipients:
                inserted = writer.execute(
                    "INSERT INTO messages (message_id, to_user_id, from_user_id, message_type, subject, body, attachments, properties, sent_at, expires_at) "
                    "VALUES (?, ?, 'system', 'update', ?, ?, '[]', '{}', ?, ?) ON CONFLICT(message_id) DO NOTHING",
                    (str(uuid.uuid5(batch, user_id)), user_id, subject, body, now, expires_at),
                ).rowcount
                if inserted:
                    writer.execute(
                        'INSERT INTO consumables (user_id, consumable_id, quantity, cooldown_until, updated_at) '
                        'VALUES (?, ?, ?, 0, ?) ON CONFLICT(user_id, consumable_id) DO UPDATE SET '
                        'quantity=consumables.quantity + excluded.quantity, updated_at=excluded.updated_at',
                        (user_id, spell['id'], quantity, now),
                    )
                    insert_admin_audit(writer, user_id, app.config['ADMIN_USER'], 'magic', '管理员发放魔法',
                                       {'spell_id': spell['id'], 'quantity': quantity})
                    delivered += inserted
        if delivered:
            app.logger.info('管理员全服直接发放魔法并发送通知 batch=%s spell_id=%d quantity=%d count=%d',
                            batch, spell['id'], quantity, delivered)
            flash(f'已向 {delivered} 位玩家发放 {spell["name"]} × {quantity}，并发送通知邮件。', 'success')
        else:
            flash('该批魔法邮件已经投递，未重复发送。', 'info')
        return redirect(url_for('magic_mail'))

    @app.route('/admin/mail', methods=['GET', 'POST'])
    @login_required
    def mail():
        connection = db()
        if request.method == 'POST':
            recipient = request.form.get('recipient', '').strip()
            subject = request.form.get('subject', '').strip()
            body = request.form.get('body', '').strip()
            try:
                days = int(request.form.get('days', '30'))
            except ValueError:
                days = 0
            if not recipient or len(recipient) > 128 or not subject or len(subject) > 120 or not body or len(body) > 4000 or not 1 <= days <= 365:
                flash('请填写有效的玩家 ID、标题、正文和 1 至 365 天的有效期。', 'error')
                return redirect(url_for('mail'))
            path = quote(str(Path(app.config['DATABASE']).resolve()), safe='/')
            with closing(sqlite3.connect(f'file:{path}?mode=rw', uri=True, timeout=3)) as writer, writer:
                writer.execute('BEGIN IMMEDIATE')
                if writer.execute('SELECT 1 FROM users WHERE user_id=?', (recipient,)).fetchone() is None:
                    flash('找不到该玩家，邮件未发送。', 'error')
                    return redirect(url_for('mail'))
                now = int(time.time())
                writer.execute(
                    'INSERT INTO messages (message_id, to_user_id, from_user_id, message_type, subject, body, '
                    'attachments, properties, sent_at, expires_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                    (str(uuid.uuid4()), recipient, 'system', 'update', subject, body, '[]', '{}', now, now + days * 86400),
                )
                insert_admin_audit(writer, recipient, app.config['ADMIN_USER'], 'mail', '管理员发送玩家邮件', {'valid_days': days})
            app.logger.info('管理员发送玩家邮件 user_id=%s', recipient)
            flash('邮件已写入玩家收件箱；游戏内展示仍需客户端确认。', 'success')
            return redirect(url_for('mail'))
        messages = connection.execute(
            'SELECT message_id, to_user_id, subject, sent_at, seen_at, expires_at FROM messages '
            "WHERE from_user_id='system' ORDER BY sent_at DESC LIMIT 100"
        ).fetchall()
        return render_template('mail.html', messages=messages)

    @app.route('/admin/wax-yield', methods=['GET', 'POST'])
    @login_required
    def wax_yield_settings():
        path = Path(app.config['WAX_YIELD_FILE'])
        try:
            current = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {'multiplier': 5}
            multiplier = current['multiplier']
            if type(multiplier) is not int or not 1 <= multiplier <= 100:
                raise ValueError('烛火倍率配置无效')
        except FileNotFoundError:
            multiplier = 5
        except (OSError, ValueError, KeyError, TypeError):
            app.logger.exception('读取烛火倍率配置失败')
            abort(503)
        if request.method == 'GET':
            return render_template('wax_yield.html', multiplier=multiplier, effective=True)
        try:
            value = int(request.form.get('multiplier', ''))
        except ValueError:
            value = 0
        if not 1 <= value <= 100:
            flash('倍率请输入 1 至 100 的整数。', 'error')
            return render_template('wax_yield.html', multiplier=multiplier, effective=True), 400
        lock_path = path.with_name(path.name + '.lock')
        try:
            with open(lock_path, 'a', encoding='utf-8') as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                try:
                    current_bytes = path.read_bytes()
                except FileNotFoundError:
                    current_bytes = None
                if current_bytes is not None:
                    backup = path.with_name(path.name + '.backup.' + uuid.uuid4().hex)
                    fd = os.open(backup, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                    with os.fdopen(fd, 'wb') as output:
                        output.write(current_bytes)
                        output.flush()
                        os.fsync(output.fileno())
                payload = json.dumps({'multiplier': value}, separators=(',', ':')).encode('utf-8')
                fd, temporary = tempfile.mkstemp(prefix='.wax-yield-', dir=path.parent)
                try:
                    os.fchmod(fd, 0o600)
                    with os.fdopen(fd, 'wb') as output:
                        output.write(payload)
                        output.flush()
                        os.fsync(output.fileno())
                    os.replace(temporary, path)
                    directory_fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
                    try:
                        os.fsync(directory_fd)
                    finally:
                        os.close(directory_fd)
                finally:
                    if os.path.exists(temporary):
                        os.unlink(temporary)
        except OSError:
            app.logger.exception('保存烛火倍率配置失败')
            flash('倍率配置保存失败，请检查数据目录权限。', 'error')
            return render_template('wax_yield.html', multiplier=value, effective=True), 503
        app.logger.info('管理员保存烛火倍率配置 multiplier=%d effective=1', value)
        flash('倍率配置已保存；后续普通烛火拾取按新倍率结算，活动专属蜡不受影响。', 'success')
        return redirect(url_for('wax_yield_settings'))

    @app.route('/admin/motd', methods=['GET', 'POST'])
    @login_required
    def motd():
        path = Path(app.config['MOTD_FILE'])
        if request.method == 'GET':
            try:
                config = json.loads(path.read_text(encoding='utf-8'))
                text = config['motd']
                if not isinstance(text, str) or len(text) > 512:
                    raise ValueError('公告配置格式无效')
            except FileNotFoundError:
                text = '本项目（SkyLine）| 公开非盈利性娱乐项目 | 感谢(ThatSkyProject)鼎力支持与驱动'
            except (OSError, ValueError, KeyError, TypeError):
                app.logger.exception('读取登录前公告失败')
                abort(503)
            return render_template('motd.html', motd=text)

        text = request.form.get('motd', '').replace('\r\n', '\n').replace('\r', '\n').strip()
        if len(text) > 512 or any(ord(char) < 32 and char not in '\n\t' for char in text):
            flash('公告最多 512 个字符，且仅允许换行与制表符作为控制字符。', 'error')
            return render_template('motd.html', motd=text), 400
        lock_path = path.with_name(path.name + '.lock')
        try:
            with open(lock_path, 'a', encoding='utf-8') as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                try:
                    current = path.read_bytes()
                except FileNotFoundError:
                    current = None
                if current is not None:
                    backup = path.with_name(path.name + '.backup.' + uuid.uuid4().hex)
                    fd = os.open(backup, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                    with os.fdopen(fd, 'wb') as output:
                        output.write(current)
                        output.flush()
                        os.fsync(output.fileno())
                payload = json.dumps({'motd': text}, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
                fd, temporary = tempfile.mkstemp(prefix='.motd-', dir=path.parent)
                try:
                    os.fchmod(fd, 0o600)
                    with os.fdopen(fd, 'wb') as output:
                        output.write(payload)
                        output.flush()
                        os.fsync(output.fileno())
                    os.replace(temporary, path)
                    directory_fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
                    try:
                        os.fsync(directory_fd)
                    finally:
                        os.close(directory_fd)
                finally:
                    if os.path.exists(temporary):
                        os.unlink(temporary)
        except OSError:
            app.logger.exception('保存登录前公告失败')
            flash('公告保存失败，请检查后台数据目录权限。', 'error')
            return render_template('motd.html', motd=text), 503
        app.logger.info('管理员更新登录前公告 length=%d backup=%s', len(text), backup.name if current else 'none')
        flash('登录前公告已保存；下次客户端请求时生效。', 'success')
        return redirect(url_for('motd'))

    broadcast_signer = URLSafeTimedSerializer(app.secret_key, salt='xysky-broadcast-preview')

    def broadcast_recipients(connection):
        recipients = [row[0] for row in connection.execute('SELECT user_id FROM users ORDER BY user_id')]
        return recipients, hashlib.sha256(json.dumps(recipients).encode()).hexdigest()

    @app.route('/admin/mail/broadcast', methods=['GET', 'POST'])
    @login_required
    def broadcast_mail():
        if request.method == 'GET':
            count = db().execute('SELECT COUNT(*) FROM users').fetchone()[0]
            return render_template('broadcast.html', count=count, subject='', body='', days=30)

        action = request.form.get('action')
        if action not in ('preview', 'edit', 'send'):
            abort(400)
        subject = request.form.get('subject', '').strip()
        body = request.form.get('body', '').replace('\r\n', '\n').replace('\r', '\n').strip()
        try:
            days = int(request.form.get('days', ''))
        except ValueError:
            days = 0
        if not subject or len(subject) > 120 or not body or len(body) > 4000 or not 1 <= days <= 365:
            if action == 'send':
                abort(400)
            flash('请输入有效的标题、正文和 1 至 365 天的有效期。', 'error')
            count = db().execute('SELECT COUNT(*) FROM users').fetchone()[0]
            return render_template('broadcast.html', count=count, subject=subject, body=body, days=request.form.get('days', '')), 400

        if action == 'edit':
            count = db().execute('SELECT COUNT(*) FROM users').fetchone()[0]
            return render_template('broadcast.html', count=count, subject=subject, body=body, days=days)

        content = hashlib.sha256(json.dumps([session['csrf_token'], subject, body, days]).encode()).hexdigest()
        if action == 'preview':
            recipients, roster = broadcast_recipients(db())
            if not recipients:
                flash('当前没有收件人，无法预览发送。', 'error')
                return render_template('broadcast.html', count=0, subject=subject, body=body, days=days), 409
            preview = broadcast_signer.dumps([str(uuid.uuid4()), content, roster])
            return render_template('broadcast.html', count=len(recipients), subject=subject, body=body, days=days, preview=preview)

        try:
            batch_id, expected_content, expected_roster = broadcast_signer.loads(request.form.get('preview', ''), max_age=900)
        except BadSignature:
            flash('预览无效或已过期，请重新预览。', 'error')
            count = db().execute('SELECT COUNT(*) FROM users').fetchone()[0]
            return render_template('broadcast.html', count=count, subject=subject, body=body, days=days), 400
        if not hmac.compare_digest(content, expected_content):
            abort(400)
        batch = uuid.UUID(batch_id)
        path = quote(str(Path(app.config['DATABASE']).resolve()), safe='/')
        now = int(time.time())
        with closing(sqlite3.connect(f'file:{path}?mode=rw', uri=True, timeout=3)) as writer, writer:
            writer.execute('BEGIN IMMEDIATE')
            recipients, roster = broadcast_recipients(writer)
            if roster != expected_roster or not recipients:
                flash('收件名单已变化或没有收件人，请重新预览。', 'error')
                return render_template('broadcast.html', count=len(recipients), subject=subject, body=body, days=days), 409
            count = 0
            for user_id in recipients:
                count += writer.execute(
                    "INSERT INTO messages (message_id, to_user_id, from_user_id, message_type, subject, body, attachments, properties, sent_at, expires_at) VALUES (?, ?, 'system', 'update', ?, ?, '[]', '{}', ?, ?) ON CONFLICT(message_id) DO NOTHING",
                    (str(uuid.uuid5(batch, user_id)), user_id, subject, body, now, now + days * 86400),
                ).rowcount
        if count:
            app.logger.info('管理员发送全服邮件 batch=%s count=%d', batch, count)
            flash(f'邮件已写入 {count} 个玩家收件箱；游戏内展示仍需客户端确认。', 'success')
        else:
            flash('该批邮件已经投递，未重复发送。', 'info')
        return redirect(url_for('mail'))

    @app.get('/admin/chat-messages')
    @login_required
    def chat_messages():
        ranges = {'24h': 86400, '7d': 7 * 86400, '30d': 30 * 86400, 'all': 30 * 86400}
        selected_range = request.args.get('range', '24h')
        if selected_range not in ranges:
            abort(400)
        player = request.args.get('player', '').strip()[:128]
        try:
            page = max(1, int(request.args.get('page', '1')))
        except ValueError:
            page = 1
        now = int(time.time())
        since = now - ranges[selected_range]
        connection = db()
        total = connection.execute('SELECT COUNT(*) FROM player_chat_archive WHERE sent_at>=? AND sent_at<=?',
                                   (now - 30 * 86400, now)).fetchone()[0]
        count_in_range = connection.execute('SELECT COUNT(*) FROM player_chat_archive WHERE sent_at>=? AND sent_at<=?',
                                            (since, now)).fetchone()[0]
        where = 'WHERE sent_at>=? AND sent_at<=?'
        params = [since, now]
        if player:
            where += ' AND sender_id=?'
            params.append(player)
        filtered_total = connection.execute(f'SELECT COUNT(*) FROM player_chat_archive {where}', params).fetchone()[0]
        pages = max(1, math.ceil(filtered_total / 50))
        page = min(page, pages)
        rows = connection.execute(
            'SELECT m.message_id,m.sender_id,COALESCE(sender.username,m.sender_id) AS sender_name,'
            'm.recipient_id,COALESCE(recipient.username,m.recipient_id) AS recipient_name,'
            'm.channel,m.level_id,m.message,m.sent_at FROM player_chat_archive m '
            'LEFT JOIN users sender ON sender.user_id=m.sender_id '
            'LEFT JOIN users recipient ON recipient.user_id=m.recipient_id '
            f'{where} ORDER BY m.sent_at DESC,m.message_id DESC LIMIT 50 OFFSET ?',
            (*params, (page - 1) * 50),
        ).fetchall()
        return render_template('chat_messages.html', messages=rows, selected_range=selected_range,
                               player=player, page=page, pages=pages, filtered_total=filtered_total,
                               count_in_range=count_in_range, total=total)

    @app.get('/admin/reports')
    @login_required
    def reports():
        state = request.args.get('state', '')
        report_type = request.args.get('type', '').strip()[:32]
        offender = request.args.get('offender', '').strip()[:128]
        if state not in ('', 'open', 'resolved', 'dismissed'):
            abort(400)
        clauses, params = [], []
        if state:
            clauses.append('r.state=?')
            params.append(state)
        if report_type:
            clauses.append('CAST(r.report_type AS TEXT)=?')
            params.append(report_type)
        if offender:
            clauses.append('r.offender_id=?')
            params.append(offender)
        where = ('WHERE ' + ' AND '.join(clauses)) if clauses else ''
        rows = db().execute(
            'SELECT r.id, r.reporter_user_id, r.offender_id, r.report_type, r.message, r.social_feed_id, r.chat_msg, '
            'r.state, r.created_at, COALESCE(reporter.username, r.reporter_user_id) AS reporter_name, '
            'COALESCE(offender.username, r.offender_id) AS offender_name '
            'FROM player_reports r LEFT JOIN users reporter ON reporter.user_id=r.reporter_user_id '
            'LEFT JOIN users offender ON offender.user_id=r.offender_id '
            f'{where} ORDER BY r.created_at DESC LIMIT 100',
            params,
        ).fetchall()
        now = int(time.time())
        report_messages = {}
        for report in rows:
            cutoff = max(now - 30 * 86400, report['created_at'] - 7 * 86400)
            recent = db().execute(
                'SELECT m.message_id,m.sender_id,m.recipient_id,m.channel,m.level_id,m.message,m.sent_at '
                'FROM player_chat_archive m WHERE m.sender_id=? AND m.sent_at>=? AND m.sent_at<=? '
                'ORDER BY (m.message_id=?) DESC,m.sent_at DESC,m.message_id DESC LIMIT 20',
                (report['offender_id'], cutoff, report['created_at'], report['chat_msg'] or ''),
            ).fetchall()
            report_messages[report['id']] = recent
        types = [row[0] for row in db().execute('SELECT DISTINCT CAST(report_type AS TEXT) FROM player_reports ORDER BY report_type').fetchall()]
        return render_template('reports.html', reports=rows, report_messages=report_messages,
                               states=('open', 'resolved', 'dismissed'), types=types,
                               selected_state=state, selected_type=report_type, offender=offender)

    @app.post('/admin/reports/<int:report_id>')
    @login_required
    def update_report(report_id):
        action = request.form.get('action')
        if action not in ('resolve', 'dismiss', 'ban'):
            abort(400)
        path = quote(str(Path(app.config['DATABASE']).resolve()), safe='/')
        with closing(sqlite3.connect(f'file:{path}?mode=rw', uri=True, timeout=3)) as writer, writer:
            writer.execute('BEGIN IMMEDIATE')
            report = writer.execute('SELECT offender_id, state FROM player_reports WHERE id=?', (report_id,)).fetchone()
            if report is None:
                abort(404)
            if action == 'ban':
                reason = request.form.get('reason', '').strip()
                try:
                    hours = int(request.form.get('hours', '0'))
                except ValueError:
                    hours = 0
                if not reason or len(reason) > 200 or not 1 <= hours <= 8760:
                    abort(400)
                writer.execute(
                    "INSERT INTO infractions (user_id, infraction_type, reason, status, expires_at, access_type, client_reason, total_points, reference_id) "
                    "VALUES (?, 'ban', ?, 'active', ?, 'login', ?, 0, ?)",
                    (report[0], reason, int(time.time()) + hours * 3600, reason, str(report_id)),
                )
                state, message = 'resolved', '已创建登录限制并将举报标记为已处理。'
            else:
                state = 'resolved' if action == 'resolve' else 'dismissed'
                message = '举报已标记为已处理。' if action == 'resolve' else '举报已驳回。'
            writer.execute('UPDATE player_reports SET state=? WHERE id=?', (state, report_id))
            insert_admin_audit(writer, report[0], app.config['ADMIN_USER'], 'moderation', '管理员处理玩家举报',
                               {'report_id': report_id, 'action': action})
        app.logger.info('管理员处理玩家举报 report_id=%d action=%s', report_id, action)
        flash(message, 'success')
        return redirect(url_for('reports'))

    @app.get('/admin/social')
    @login_required
    def social():
        state = request.args.get('state', '')
        author = request.args.get('author', '').strip()[:128]
        query = request.args.get('search', '').strip()[:120]
        if state not in ('', 'normal', 'hidden'):
            abort(400)
        clauses, params = [], []
        if state == 'normal':
            clauses.append('f.is_poisoned=0')
        elif state == 'hidden':
            clauses.append('f.is_poisoned=1')
        if author:
            clauses.append('f.author_id=?')
            params.append(author)
        if query:
            clauses.append("COALESCE(f.message, '') LIKE ? ESCAPE '\\'")
            escaped = query.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
            params.append(f'%{escaped}%')
        where = ('WHERE ' + ' AND '.join(clauses)) if clauses else ''
        feeds = db().execute(
            'SELECT f.social_feed_id, f.author_id, COALESCE(u.username, f.author_id) AS author_name, f.pool_type, '
            'f.pool_name, f.level_id, f.message, f.state, f.is_poisoned, f.create_at, f.expire_at, '
            'f.total_report_count, f.total_hide_count, f.total_like_count, '
            '(SELECT COUNT(*) FROM social_feed_reports r WHERE r.social_feed_id=f.social_feed_id) AS report_count '
            'FROM social_feeds f LEFT JOIN users u ON u.user_id=f.author_id '
            f'{where} ORDER BY f.created_at DESC LIMIT 100',
            params,
        ).fetchall()
        return render_template('social.html', feeds=feeds, selected_state=state, author=author, search=query)

    @app.post('/admin/social/<feed_id>')
    @login_required
    def update_social(feed_id):
        action = request.form.get('action')
        if len(feed_id) > 160 or action not in ('hide', 'restore'):
            abort(400)
        value = 1 if action == 'hide' else 0
        path = quote(str(Path(app.config['DATABASE']).resolve()), safe='/')
        with closing(sqlite3.connect(f'file:{path}?mode=rw', uri=True, timeout=3)) as writer, writer:
            writer.execute('BEGIN IMMEDIATE')
            row = writer.execute('SELECT author_id FROM social_feeds WHERE social_feed_id=?', (feed_id,)).fetchone()
            if row is None:
                abort(404)
            changed = writer.execute('UPDATE social_feeds SET is_poisoned=? WHERE social_feed_id=?', (value, feed_id)).rowcount
            if changed:
                insert_admin_audit(writer, row[0], app.config['ADMIN_USER'], 'moderation', '管理员审核玩家社交内容', {'action': action})
        if not changed:
            abort(404)
        app.logger.info('管理员更新社交内容审核状态 action=%s', action)
        flash('内容已隐藏。' if value else '内容已恢复。', 'success')
        return redirect(url_for('social'))

    @app.get('/admin/logs')
    @login_required
    def logs():
        files = app.config['LOG_FILES']
        selected = request.args.get('source', next(iter(files)))
        if selected not in files:
            abort(404)
        try:
            lines = int(request.args.get('lines', '100'))
        except ValueError:
            lines = 100
        if lines not in (100, 500, 2000):
            abort(400)
        try:
            with open(files[selected], 'rb') as f:
                f.seek(0, os.SEEK_END)
                size = f.tell()
                f.seek(max(0, size - 2 * 1024 * 1024))
                content = b''.join(f.readlines()[-lines:]).decode('utf-8', errors='replace')
        except OSError:
            content = '日志暂时不可用。'
        return render_template('logs.html', files=files, selected=selected, lines=lines, content=content)

    return app
