import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
import season_editor
from types import SimpleNamespace
from unittest.mock import patch

from itsdangerous import URLSafeTimedSerializer
from werkzeug.security import generate_password_hash

from app import MonitorSampler, create_app, sample_admin_metrics


class AdminTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.temp.name, 'users.db')
        con = sqlite3.connect(self.path)
        con.executescript('''
            CREATE TABLE users (user_id TEXT PRIMARY KEY, username TEXT, email TEXT, device_name TEXT,
                client_version TEXT, created_at INTEGER, last_login INTEGER);
            CREATE TABLE player_status (user_id TEXT PRIMARY KEY, is_online INTEGER, joinable INTEGER, level_id TEXT, last_seen INTEGER);
            CREATE TABLE currency (user_id TEXT PRIMARY KEY, candles INTEGER, hearts INTEGER, wax INTEGER,
                season_candle INTEGER, prestige INTEGER, updated_at INTEGER DEFAULT 0);
            CREATE TABLE infractions (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT, infraction_type TEXT,
                reason TEXT, status TEXT, created_at INTEGER DEFAULT 0, expires_at INTEGER, access_type TEXT,
                client_reason TEXT, total_points INTEGER);
            CREATE TABLE item_unlocks (user_id TEXT, unlock_id TEXT, unlock_type TEXT, source TEXT, ack INTEGER,
                dyes TEXT, upgrade_count INTEGER DEFAULT 0, unlocked_at INTEGER DEFAULT 0, UNIQUE(user_id,unlock_id));
            CREATE TABLE world_unlocks (user_id TEXT, unlock_id TEXT, unlock_type TEXT, source TEXT, ack INTEGER,
                unlocked_at INTEGER DEFAULT 0, UNIQUE(user_id,unlock_id));
            CREATE TABLE collectibles (user_id TEXT, collectible_id TEXT, collected_at INTEGER DEFAULT 0, used INTEGER DEFAULT 0,
                carrying INTEGER DEFAULT 0, level INTEGER DEFAULT 2, permanent_level INTEGER DEFAULT 1, updated_at INTEGER DEFAULT 0,
                UNIQUE(user_id,collectible_id));
            CREATE TABLE wing_buffs (user_id TEXT, name TEXT, collected INTEGER DEFAULT 0, deposited INTEGER DEFAULT 0,
                deposit_id INTEGER DEFAULT 0, last_conversion INTEGER DEFAULT 0, collected_at INTEGER DEFAULT 0, UNIQUE(user_id,name));
            CREATE TABLE friendships (user_id TEXT, friend_id TEXT, custom_name TEXT, relationship_level INTEGER,
                abilities TEXT, hints TEXT, given INTEGER, recvd INTEGER, soft_deleted INTEGER, blocked INTEGER, created_at INTEGER);
            CREATE TABLE free_gifts (from_user_id TEXT, to_user_id TEXT);
            CREATE TABLE devices (device_id TEXT PRIMARY KEY, user_id TEXT, device_name TEXT, platform TEXT,
                os_version TEXT, install_source TEXT, created_at INTEGER);
            CREATE TABLE sessions (session_token TEXT PRIMARY KEY, user_id TEXT, device_id TEXT, session_id TEXT,
                created_at INTEGER, expires_at INTEGER);
            CREATE TABLE outfits (user_id TEXT PRIMARY KEY, outfit_data TEXT, updated_at INTEGER);
            CREATE TABLE messages (message_id TEXT PRIMARY KEY, to_user_id TEXT, from_user_id TEXT,
                message_type TEXT, subject TEXT, body TEXT, attachments TEXT, properties TEXT,
                sent_at INTEGER, seen_at INTEGER, expires_at INTEGER);
            CREATE TABLE player_reports (id INTEGER PRIMARY KEY AUTOINCREMENT, reporter_user_id TEXT NOT NULL,
                offender_id TEXT NOT NULL, report_type INTEGER DEFAULT 0, message TEXT, social_feed_id TEXT,
                chat_msg TEXT, state TEXT DEFAULT 'open', created_at INTEGER DEFAULT 0);
            CREATE TABLE consumables (user_id TEXT, consumable_id INTEGER, quantity INTEGER DEFAULT 0,
                cooldown_until INTEGER DEFAULT 0, updated_at INTEGER DEFAULT 0,
                UNIQUE(user_id, consumable_id));
        ''')
        for index in range(23):
            user_id = f'user-{index:02}'
            username = '<script>test</script>' if index == 0 else f'测试玩家_{index:02}'
            con.execute('INSERT INTO users VALUES (?, ?, ?, ?, ?, ?, ?)',
                        (user_id, username, 'test@example.test', 'device', '0.35.1', 1700000000, 1700000000 + index))
            con.execute('INSERT INTO player_status VALUES (?, ?, ?, ?, ?)', (user_id, index == 0, 0, '123', 1700000000))
            con.execute('INSERT INTO currency (user_id,candles,hearts,wax,season_candle,prestige) VALUES (?, ?, ?, ?, ?, ?)', (user_id, 2, 3, 4, 5, 6))
        self.slots = ('body', 'wing', 'hair', 'mask', 'neck', 'feet', 'horn', 'face', 'prop', 'hat')
        self.outfit = json.dumps({**{slot: {'id': 1, 'tex': 7} for slot in self.slots},
                                  'height': 0.25, 'scale': 0.125, 'voice': 3, 'attitude': 2,
                                  'seed': 0, 'refreshversion': 4})
        con.execute('INSERT INTO outfits VALUES (?, ?, ?)', ('user-00', self.outfit, 0))
        self.season = os.path.join(self.temp.name, 'season.yaml')
        with open(self.season, 'w') as f:
            f.write('anchors:\n  season_ap32: \'2026-10-16T15:00:00\'\n  season_ap31: \'2026-01-05T21:13:20\'\n  seasons: \'2020-04-20T15:00:00\'\ncollections:\n- id: season_ap32\n  title: Season AP32\n  enabled: true\n  events:\n  - id: season_32\n    anchor: season_ap32\n    duration: 86400\n- id: season_ap31\n  title: Season AP31\n  enabled: true\n  events:\n  - id: quest_ap31_fetch_01\n    anchor: season_ap31\n    duration: 99999999\n- id: seasons\n  title: Seasons\n  enabled: true\n  events:\n  - id: season_31\n    anchor: seasons\n    offset: 5d\n    duration: 86400\n  - id: season_31_start_shop\n    anchor: seasons\n    offset: 5d\n    duration: 99999999\n')
        self.wax_yield_file = os.path.join(self.temp.name, 'wax_yield.json')
        self.build_version_file = os.path.join(self.temp.name, 'build_version.json')
        with open(self.build_version_file, 'w') as f:
            json.dump({'maintenance_mode': False, 'maintenance_msg': ''}, f)
        self.event_file = os.path.join(self.temp.name, 'activities.yml')
        with open(self.event_file, 'w') as f:
            f.write("collections:\n- id: test_activity\n  title: Test Activity\n  enabled: true\n  events:\n  - id: activity_one\n    at: '2026-01-01T00:00:00'\n    duration: 1000\n    enabled: true\n  - id: activity_two\n    at: '2026-01-01T00:00:00'\n    duration: 1000\n    enabled: true\n")
        self.catalog = os.path.join(self.temp.name, 'items.json')
        with open(self.catalog, 'w') as f:
            items = [{'type': slot, 'id': value, 'name': slot + str(value)} for slot in self.slots for value in (1, 2)]
            items.extend([
                {'type': 'hair', 'id': 298050356, 'name': 'CharSkyKid_Hair_AP05Director_01'},
                {'type': 'mask', 'id': 570479295, 'name': 'CharSkyKid_Mask_AP05Musician_01'},
            ])
            json.dump(items, f)
        self.map_defs = os.path.join(self.temp.name, 'map_defs.json')
        with open(self.map_defs, 'w') as f:
            json.dump({'get_map_defs': [{'type': 'wing_buff', 'name': 'l_Dawn_0'},
                                        {'type': 'collectible', 'name': 'ignored', 'level': 'NewMap'},
                                        {'type': 'collectible', 'name': 'ignored2', 'level': 'NewMap'},
                                        {'type': 'wing_buff', 'name': 'l_Credits_0', 'level': 'Credits'}]}, f)
        self.collect_defs = os.path.join(self.temp.name, 'collect_defs.json')
        with open(self.collect_defs, 'w') as f:
            json.dump([{'name': 'point', 'max_level': 4}, {'name': 'come', 'max_level': 4}, {'name': 'zero', 'max_level': 0}], f)
        self.localizable_strings = os.path.join(self.temp.name, 'Localizable.strings')
        with open(self.localizable_strings, 'w') as f:
            f.write('"consumable_name_tiny" = "小不点魔法";\n')
        self.consumable_defs = os.path.join(self.temp.name, 'consumable_defs.json')
        with open(self.consumable_defs, 'w') as f:
            json.dump({'get_consumable_defs': [
                {'id': 77, 'name': 'tiny', 'category': 'spell'},
                {'id': 78, 'name': 'costume', 'category': 'outfit'},
            ]}, f)
        self.unlock_preset = os.path.join(self.temp.name, 'unlock_preset.json')
        with open(self.unlock_preset, 'w') as f:
            json.dump({'world_entries': [['come', 'emote'], ['dawn_dummy_0', 'dummy']], 'level_flags': ['FinishedIntro', 'DayHub']}, f)
        con.execute('INSERT INTO item_unlocks (user_id) VALUES (?)', ('user-00',))
        con.commit()
        con.close()
        self.app = create_app({
            'TESTING': True,
            'DATABASE': self.path,
            'ITEM_CATALOG': self.catalog,
            'CONSUMABLE_DEFS': self.consumable_defs,
            'LOCALIZABLE_STRINGS': self.localizable_strings,
            'MAP_DEFS': self.map_defs,
            'COLLECT_DEFS': self.collect_defs,
            'UNLOCK_PRESET': self.unlock_preset,
            'SEASON_FILE': self.season,
            'EVENT_DIR': self.temp.name,
            'WAX_YIELD_FILE': self.wax_yield_file,
            'BUILD_VERSION_FILE': self.build_version_file,
            'LOG_FILES': {'账号服务': os.path.join(self.temp.name, 'account.log'), '实时游戏服务': os.path.join(self.temp.name, 'udp.log')},
            'SECRET_KEY': 'test-secret',
            'ADMIN_USER': 'admin',
            'PASSWORD_HASH': generate_password_hash('test-password'),
        })
        self.client = self.app.test_client()
        self.systemctl = patch('app.subprocess.run', return_value=SimpleNamespace(returncode=0, stdout='Wed 2026-11-25 00:00:00 CST'))
        self.systemctl.start()

    def tearDown(self):
        self.systemctl.stop()
        self.temp.cleanup()

    def csrf(self):
        self.client.get('/admin/login', base_url='https://localhost')
        with self.client.session_transaction() as state:
            return state['csrf_token']

    def login(self):
        return self.client.post('/admin/login', data={
            'username': 'admin', 'password': 'test-password', 'csrf_token': self.csrf(),
        }, base_url='https://localhost')

    def test_sidebar_navigation_layout(self):
        self.login()
        response = self.client.get('/admin/')
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn('class="sidebar"', html)
        self.assertIn('aria-label="主菜单"', html)
        self.assertIn('/admin/wax-yield', html)
        wax_link = re.search(r'<a class="primary-nav__link[^"]*" href="/admin/wax-yield"[^>]*>(.*?)</a>', html, re.S)
        self.assertIsNotNone(wax_link)
        self.assertIn('<svg', wax_link.group(1))
        self.assertIn('<span>烛火倍率</span>', wax_link.group(1))
        self.assertNotIn('class="site-header"', html)

    def test_mobile_menu_script_policy(self):
        self.login()
        response = self.client.get('/admin/')
        self.assertEqual(response.status_code, 200)
        policy = dict(
            directive.strip().split(None, 1)
            for directive in response.headers['Content-Security-Policy'].split(';')
            if directive.strip()
        )
        self.assertEqual(policy.get('script-src'), "'self'")
        self.assertEqual(policy['default-src'], "'none'")
        html = response.get_data(as_text=True)
        self.assertIn('/static/admin.js?', html)
        self.assertIn('aria-controls="sidebar-nav"', html)
        with self.client.get('/static/admin.js') as script:
            self.assertEqual(script.status_code, 200)
            self.assertIn('javascript', script.content_type)
            self.assertIn("menuToggle.addEventListener('click'", script.get_data(as_text=True))

    def test_monitor_sampler_reads_database_and_service_metrics(self):
        sampler = MonitorSampler(self.app)
        game = sampler._game()
        self.assertTrue(game['available'])
        self.assertEqual(game['user_count'], 23)
        self.assertEqual(game['online_count'], 0)
        self.assertGreater(game['database_bytes'], 0)

        output = '\n'.join((
            'Id=sky-xysky', 'ActiveState=active', 'SubState=running', 'MainPID=123',
            'ActiveEnterTimestampMonotonic=1000000', 'NRestarts=2',
            'CPUUsageNSec=10000000', 'MemoryCurrent=1048576', '',
        ))
        with patch('app.subprocess.run', return_value=SimpleNamespace(returncode=0, stdout=output)):
            services = sampler._services(20, 100)
        account = services[0]
        self.assertTrue(account['active'])
        self.assertEqual(account['pid'], 123)
        self.assertEqual(account['restart_count'], 2)
        self.assertEqual(account['uptime_seconds'], 99.0)
        self.assertEqual(account['memory_bytes'], 1048576)

    def test_monitor_faults_marks_unavailable_journal_units(self):
        sampler = MonitorSampler(self.app)
        with patch('app.subprocess.run', return_value=SimpleNamespace(returncode=1, stdout='')):
            faults = sampler._faults(time.monotonic() + 1)
        self.assertFalse(faults['available'])
        self.assertIsNone(faults['error_count'])
        self.assertIsNone(faults['by_unit']['xysky-motd-proxy'])
        self.assertIsNone(faults['by_unit']['xysky-admin'])

    def test_monitor_sampler_snapshot_shape(self):
        sampler = MonitorSampler(self.app)
        host = {'cpu_percent': None, 'load': None, 'memory': None, 'swap': None,
                'disk': None, 'uptime_seconds': None}
        with patch.object(sampler, '_host', return_value=host):
            snapshot = sampler.snapshot()
        self.assertEqual(set(snapshot), {'sampled_at', 'host', 'services', 'network', 'ports', 'game', 'faults'})
        self.assertGreater(snapshot['sampled_at'], 0)
        self.assertEqual(len(snapshot['services']), 4)
        self.assertEqual(len(snapshot['ports']), 9)
        self.assertEqual(snapshot['game']['user_count'], 23)
        self.assertIn('cpu_percent', snapshot['host'])
        self.assertIn('interfaces', snapshot['network'])
        self.assertIn('error_count', snapshot['faults'])

    def test_monitor_page_and_authenticated_data_endpoint(self):
        self.assertEqual(self.client.get('/admin/monitor').status_code, 302)
        self.assertEqual(self.client.get('/admin/api/monitor').status_code, 302)
        self.login()
        page = self.client.get('/admin/monitor')
        self.assertEqual(page.status_code, 200)
        html = page.get_data(as_text=True)
        self.assertIn('服务监控', html)
        self.assertIn('/static/monitor.js?', html)
        self.assertIn('/admin/api/monitor', html)
        with self.client.get('/static/monitor.js') as script:
            self.assertEqual(script.status_code, 200)
            self.assertIn('window.setInterval(refresh, 1000)', script.get_data(as_text=True))

        expected = {
            'sampled_at': 1800000000,
            'host': {'cpu_percent': 12.5},
            'services': [],
            'network': {'interfaces': []},
            'ports': [],
            'game': {'available': True, 'user_count': 23, 'online_count': 1},
            'faults': {'available': True, 'error_count': 0, 'authorization_count': 0},
        }
        with patch('app.MonitorSampler.snapshot', return_value=expected):
            response = self.client.get('/admin/api/monitor')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), expected)
        self.assertEqual(response.headers['Cache-Control'], 'no-store')

    def test_authentication_and_csrf(self):
        self.assertEqual(self.client.get('/admin/').status_code, 302)
        self.assertEqual(self.client.get('/admin/users').status_code, 302)
        self.assertEqual(self.client.get('/admin/user/user-00').status_code, 302)
        self.assertEqual(self.client.post('/admin/login', data={'username': 'admin', 'password': 'test-password'}).status_code, 400)
        response = self.login()
        self.assertEqual(response.status_code, 302)
        cookie = response.headers.get('Set-Cookie', '')
        self.assertIn('HttpOnly', cookie)
        self.assertIn('Secure', cookie)
        self.assertIn('SameSite=Strict', cookie)
        self.assertEqual(self.client.get('/admin/').status_code, 200)
        self.assertEqual(self.client.post('/admin/logout').status_code, 400)
        with self.client.session_transaction() as state:
            token = state.get('csrf_token')
        if not token:
            self.client.get('/admin/')
            with self.client.session_transaction() as state:
                token = state['csrf_token']
        self.assertEqual(self.client.post('/admin/logout', data={'csrf_token': token}).status_code, 302)
        self.assertEqual(self.client.get('/admin/').status_code, 302)

    def test_wrong_password_and_rate_limit(self):
        token = self.csrf()
        for _ in range(5):
            response = self.client.post('/admin/login', data={
                'username': 'admin', 'password': 'wrong', 'csrf_token': token,
            })
            self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.post('/admin/login', data={
            'username': 'admin', 'password': 'wrong', 'csrf_token': token,
        }).status_code, 429)

    def test_dashboard_users_details_and_pagination(self):
        self.login()
        self.assertEqual(self.client.get('/admin/').status_code, 200)
        response = self.client.get('/admin/users?search=测试玩家_0')
        self.assertEqual(response.status_code, 200)
        self.assertIn('测试玩家_01', response.get_data(as_text=True))
        response = self.client.get('/admin/users?page=2')
        self.assertEqual(response.status_code, 200)
        self.assertIn('&lt;script&gt;test&lt;/script&gt;', response.get_data(as_text=True))
        self.assertNotIn('<script>test</script>', response.get_data(as_text=True))
        self.assertEqual(self.client.get('/admin/users?search=%25').status_code, 200)
        self.assertEqual(self.client.get('/admin/users?page=garbage').status_code, 200)
        self.assertEqual(self.client.get('/admin/user/user-00').status_code, 200)
        self.assertEqual(self.client.get('/admin/user/missing').status_code, 404)

    def test_magic_mail_single_and_broadcast_delivery(self):
        self.login()
        self.assertEqual(self.client.get('/admin/magic').status_code, 200)
        self.assertIn('小不点魔法', self.client.get('/admin/magic').get_data(as_text=True))
        with self.client.session_transaction() as state:
            token = state['csrf_token']
        common = {'csrf_token': token, 'spell_id': '77', 'quantity': '3', 'subject': '魔法礼物',
                  'body': '请查收', 'days': '30'}
        single = self.client.post('/admin/magic', data={**common, 'action': 'send_one', 'recipient': 'user-00'})
        self.assertEqual(single.status_code, 302)
        with sqlite3.connect(self.path) as con:
            row = con.execute('SELECT to_user_id, attachments, properties FROM messages').fetchone()
            self.assertEqual(row, ('user-00', '[]', '{}'))
            self.assertEqual(con.execute('SELECT quantity FROM consumables WHERE user_id=? AND consumable_id=?',
                                         ('user-00', 77)).fetchone(), (3,))
            con.execute('DELETE FROM messages')
            con.execute('DELETE FROM consumables')
        preview_response = self.client.post('/admin/magic', data={**common, 'action': 'preview_all'})
        self.assertEqual(preview_response.status_code, 200)
        html = preview_response.get_data(as_text=True)
        self.assertIn('确认发放给 23 位玩家', html)
        preview = re.search(r'name="preview" value="([^"]+)"', html).group(1)
        payload = {**common, 'action': 'send_all', 'preview': preview}
        self.assertEqual(self.client.post('/admin/magic', data=payload).status_code, 302)
        self.assertEqual(self.client.post('/admin/magic', data=payload).status_code, 302)
        with sqlite3.connect(self.path) as con:
            self.assertEqual(con.execute('SELECT COUNT(*), COUNT(DISTINCT to_user_id) FROM messages').fetchone(), (23, 23))
            self.assertEqual(con.execute('SELECT attachments, properties FROM messages LIMIT 1').fetchone(), ('[]', '{}'))
            self.assertEqual(con.execute('SELECT COUNT(*), MIN(quantity), MAX(quantity), SUM(quantity) FROM consumables').fetchone(),
                             (23, 3, 3, 69))
        self.assertEqual(self.client.post('/admin/magic', data={**common, 'action': 'send_one',
                                                                 'recipient': 'user-00', 'spell_id': '78'}).status_code, 400)

    def test_mail_validation_and_delivery(self):
        self.login()
        self.client.get('/admin/mail')
        with self.client.session_transaction() as state:
            token = state['csrf_token']
        payload = {'csrf_token': token, 'recipient': 'user-00', 'subject': '<test>', 'body': 'hello', 'days': '30'}
        self.assertEqual(self.client.post('/admin/mail', data=payload).status_code, 302)
        con = sqlite3.connect(self.path)
        row = con.execute('SELECT to_user_id, subject, body FROM messages').fetchone()
        self.assertEqual(row, ('user-00', '<test>', 'hello'))
        self.assertIn('&lt;test&gt;', self.client.get('/admin/mail').get_data(as_text=True))
        for changes in ({'recipient': 'missing'}, {'days': '0'}, {'subject': ''}):
            self.client.post('/admin/mail', data={**payload, **changes})
        self.assertEqual(con.execute('SELECT COUNT(*) FROM messages').fetchone()[0], 1)
        con.close()
        self.assertEqual(self.client.post('/admin/mail', data={}).status_code, 400)

    def test_broadcast_preview_and_idempotent_delivery(self):
        url = '/admin/mail/broadcast'
        self.assertEqual(self.client.get(url).status_code, 302)
        self.login()
        self.assertIn(url, self.client.get('/admin/mail').get_data(as_text=True))
        self.assertIn('预览全服邮件', self.client.get(url).get_data(as_text=True))
        with self.client.session_transaction() as state:
            token = state['csrf_token']
        body = '<script>测试</script>\n' + '中' * 3970
        data = {'csrf_token': token, 'subject': '<通知>', 'body': body, 'days': '30'}
        response = self.client.post(url, data={**data, 'action': 'preview'}, content_type='multipart/form-data')
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn('确认发送给 23 位玩家', html)
        self.assertIn('&lt;script&gt;测试&lt;/script&gt;', html)
        preview = re.search(r'name="preview" value="([^"]+)"', html).group(1)
        payload = {**data, 'body': body.replace('\n', '\r\n'), 'preview': preview}
        self.assertIn('撰写邮件', self.client.post(url, data={**payload, 'action': 'edit'}, content_type='multipart/form-data').get_data(as_text=True))
        with sqlite3.connect(self.path) as con:
            self.assertEqual(con.execute('SELECT COUNT(*) FROM messages').fetchone()[0], 0)
            response = self.client.post(url, data={**payload, 'action': 'send'}, content_type='multipart/form-data', follow_redirects=True)
            self.assertIn('邮件已写入 23 个玩家收件箱', response.get_data(as_text=True))
            response = self.client.post(url, data={**payload, 'action': 'send'}, content_type='multipart/form-data', follow_redirects=True)
            self.assertIn('该批邮件已经投递，未重复发送', response.get_data(as_text=True))
            self.assertEqual(con.execute('SELECT COUNT(*), COUNT(DISTINCT to_user_id) FROM messages').fetchone(), (23, 23))
            self.assertEqual(con.execute('SELECT subject, body, expires_at - sent_at FROM messages LIMIT 1').fetchone(), ('<通知>', body, 30 * 86400))
        con.close()

    def test_broadcast_rejects_unconfirmed_changed_or_expired_preview(self):
        url = '/admin/mail/broadcast'
        self.login()
        self.assertEqual(self.client.get(url).status_code, 200)
        with self.client.session_transaction() as state:
            token = state['csrf_token']
        data = {'csrf_token': token, 'subject': '通知', 'body': '正文', 'days': '30'}
        self.assertEqual(self.client.post(url, data={**data, 'action': 'send'}).status_code, 400)
        self.assertEqual(self.client.post(url, data={**data, 'action': 'preview', 'days': '0'}).status_code, 400)
        html = self.client.post(url, data={**data, 'action': 'preview'}).get_data(as_text=True)
        preview = re.search(r'name="preview" value="([^"]+)"', html).group(1)
        payload = {**data, 'action': 'send', 'preview': preview}
        self.assertEqual(self.client.post(url, data={**payload, 'csrf_token': ''}).status_code, 400)
        self.assertEqual(self.client.post(url, data={**payload, 'body': '已修改'}).status_code, 400)
        self.assertEqual(self.client.post(url, data={**payload, 'preview': preview + 'broken'}).status_code, 400)
        signer = URLSafeTimedSerializer(self.app.secret_key, salt='xysky-broadcast-preview')
        preview_data = signer.loads(preview)
        with patch('itsdangerous.TimestampSigner.get_timestamp', return_value=int(time.time()) - 901):
            expired_token = signer.dumps(preview_data)
        expired = self.client.post(url, data={**payload, 'preview': expired_token})
        self.assertEqual(expired.status_code, 400)
        self.assertIn('预览无效或已过期', expired.get_data(as_text=True))
        with sqlite3.connect(self.path) as con:
            con.execute("UPDATE users SET user_id='replacement' WHERE user_id='user-01'")
        changed = self.client.post(url, data=payload)
        self.assertEqual(changed.status_code, 409)
        self.assertIn('收件名单已变化', changed.get_data(as_text=True))
        with con:
            self.assertEqual(con.execute('SELECT COUNT(*) FROM messages').fetchone()[0], 0)
        con.close()

    def test_event_level_enabled_toggle(self):
        text = open(self.event_file).read()
        self.assertEqual(self.client.get('/admin/seasons?source=activities.yml').status_code, 302)
        self.login()
        self.client.get('/admin/seasons?source=activities.yml')
        with self.client.session_transaction() as state:
            token = state['csrf_token']
        data = {'csrf_token': token, 'source': 'activities.yml', 'action': 'event', 'collection': 'test_activity', 'selected': 'activity_one', 'enabled': 'false', 'config_hash': hashlib.sha256(text.encode()).hexdigest()}
        preview = self.client.post('/admin/seasons/preview', data=data)
        self.assertEqual(preview.status_code, 200)
        self.assertIn('enabled: false', preview.get_data(as_text=True))
        self.assertEqual(self.client.post('/admin/seasons/save', data=data).status_code, 302)
        saved = open(self.event_file).read()
        self.assertIn('activity_one\n    at: \'2026-01-01T00:00:00\'\n    duration: 1000\n    enabled: false', saved)
        self.assertIn('activity_two\n    at: \'2026-01-01T00:00:00\'\n    duration: 1000\n    enabled: true', saved)
        reloaded = season_editor.collections(saved)[0]['event_details']
        self.assertEqual([event['enabled'] for event in reloaded], [False, True])
        self.assertEqual(reloaded[0]['schedule_kind'], '固定时间窗（配置推算）')
        self.assertEqual(reloaded[0]['start'].isoformat(), '2026-01-01T00:00:00+08:00')

    def test_season_main_preview_preserves_tasks(self):
        text = ('anchors:\n  season_ap32: \'2026-10-16T15:00:00\'\n  season_ap31: \'2026-01-05T21:13:20\'\n  seasons: \'2020-04-20T15:00:00\'\n'
                'collections:\n- id: season_ap32\n  title: AP32\n  enabled: true\n  events:\n'
                '  - id: season_32\n    anchor: season_ap32\n    duration: 100\n'
                '  - id: quest_ap32\n    anchor: season_ap32\n    duration: 200\n'
                '- id: season_ap31\n  title: AP31\n  enabled: true\n  events:\n'
                '  - id: quest_ap31_fetch_01\n    anchor: season_ap31\n    duration: 99999999\n'
                '- id: seasons\n  title: Seasons\n  enabled: true\n  events:\n'
                '  - id: season_31\n    anchor: seasons\n    offset: 5d\n    duration: 100\n    enabled: false\n'
                '  - id: season_31_start_shop\n    anchor: seasons\n    offset: 5d\n    duration: 99999999\n')
        changed = season_editor.apply(text, 'select', 'season_31', '2026-11-20T15:00', '2026-12-04T15:00')
        self.assertIn('id: season_31\n    enabled: true\n    at: \'2026-11-20T15:00:00\'\n    duration: 20160', changed)
        self.assertIn("season_ap31: '2026-11-20T15:00:00'", changed)
        self.assertIn('id: quest_ap31_fetch_01\n    anchor: season_ap31\n    duration: 99999999', changed)
        parsed = season_editor.collections(changed)
        quest = next(event for group in parsed if group['id'] == 'season_ap31' for event in group['event_details'] if event['id'] == 'quest_ap31_fetch_01')
        self.assertEqual(quest['start'].isoformat(), '2026-11-20T15:00:00+08:00')
        self.assertEqual(quest['schedule_kind'], '固定时间窗（配置推算）')
        self.assertIn('id: season_32\n    anchor: season_ap32\n    duration: 100', changed)
        self.assertIn('id: season_ap31\n  title: AP31\n  enabled: true', changed)
        self.assertIn("id: season_31_start_shop\n    at: '2026-11-20T15:00:00'\n    duration: 99999999", changed)
        self.assertIn('id: season_ap32\n  title: AP32\n  enabled: false', changed)
        overlapped = season_editor.apply(text, 'select', 'season_31', '2026-10-16T15:00', '2026-10-30T15:00')
        self.assertIn("id: season_32\n    at: '2026-10-16T14:59:00'\n    duration: 1", overlapped)
        self.assertIn('id: season_31\n    enabled: true\n    at: \'2026-10-16T15:00:00\'\n    duration: 20160', overlapped)
        clear_base = season_editor.apply(text, 'select', 'season_31', '2026-11-24T15:00', '2026-12-04T15:00')
        cleared = season_editor.apply(clear_base, 'clear', 'season_31')
        self.assertIn('id: season_ap31\n  title: AP31\n  enabled: false', cleared)
        self.assertIn("id: season_31\n    enabled: false\n    at: '2000-01-01T00:00:00'\n    duration: 1", cleared)
        self.assertIn("id: season_31_start_shop\n    at: '2000-01-01T00:00:00'\n    duration: 1", cleared)
        self.assertIn('id: season_32\n    anchor: season_ap32\n    duration: 100', cleared)
        cleared_direct = season_editor.apply(text, 'clear', 'season_32')
        self.assertIn("id: season_32\n    enabled: false\n    at: '2000-01-01T00:00:00'\n    duration: 1", cleared_direct)
        self.assertIn('id: season_ap32\n  title: AP32\n  enabled: false', cleared_direct)
        future = season_editor.apply(text, 'select', 'season_31', '2027-01-01T15:00', '2027-01-15T15:00')
        future_cleared = season_editor.apply(future, 'clear', 'season_31')
        self.assertIn("id: season_31\n    enabled: false\n    at: '2000-01-01T00:00:00'\n    duration: 1", future_cleared)
        self.assertIn('id: season_ap31\n  title: AP31\n  enabled: false', future_cleared)

    def test_malformed_main_owner_returns_configuration_error(self):
        text = ("anchors:\n  season_ap11: '2027-01-01T00:00:00'\n"
                "collections:\n- id: seasons\n  title: Seasons\n  events:\n"
                "  - id: season_11\n    at: '2027-01-01T00:00:00'\n    duration: 100\n")
        with self.assertRaisesRegex(ValueError, '所属集合缺少 title 或 enabled'):
            season_editor.main_windows(text)

    def test_invalid_main_duration_and_duplicate_collections_are_rejected(self):
        missing_duration = ("anchors:\n  season_ap11: '2027-01-01T00:00:00'\n"
                            "collections:\n- id: season_ap11\n  title: AP11\n  enabled: true\n  events: []\n"
                            "- id: seasons\n  title: Seasons\n  enabled: true\n  events:\n"
                            "  - id: season_11\n    at: '2027-01-01T00:00:00'\n")
        with self.assertRaisesRegex(ValueError, 'season_11 的时长无效'):
            season_editor.main_windows(missing_duration)
        duplicate = ("anchors:\n  season_ap11: '2027-01-01T00:00:00'\n"
                     "collections:\n- id: season_ap11\n  title: AP11\n  enabled: true\n  events: []\n"
                     "- id: seasons\n  title: One\n  enabled: true\n  events:\n"
                     "  - id: season_11\n    at: '2027-01-01T00:00:00'\n    duration: 100\n"
                     "- id: seasons\n  title: Two\n  enabled: false\n  events: []\n")
        with self.assertRaisesRegex(ValueError, '活动集合 ID 重复'):
            season_editor.main_windows(duplicate)

    def test_historical_season_schedule_can_be_selected(self):
        text = ("anchors:\n  season_ap09: '2021-04-05T15:00:00'\n  season_ap11: '2021-07-06T15:00:00'\n"
                "collections:\n- id: season_ap09\n  title: AP09\n  enabled: false\n  events:\n  - id: quest_ap09\n    anchor: season_ap09\n    duration: 99999999\n"
                "- id: season_ap11\n  title: AP11\n  enabled: false\n  events:\n  - id: quest_ap11\n    anchor: season_ap11\n    duration: 99999999\n"
                "- id: seasons\n  title: Seasons\n  enabled: true\n  events:\n  - id: season_09\n    at: '2000-01-01T00:00:00'\n    duration: 1\n  - id: season_11\n    at: '2000-01-01T00:00:00'\n    duration: 1\n")
        rows = season_editor.main_windows(text)
        self.assertEqual({row['id'] for row in rows}, {'season_09', 'season_11'})
        changed = season_editor.apply(text, 'select', 'season_11', '2026-12-01T15:00', '2026-12-15T15:00')
        self.assertIn("id: season_11\n    enabled: true\n    at: '2026-12-01T15:00:00'", changed)
        self.assertIn("season_ap11: '2026-12-01T15:00:00'", changed)
        parsed = {item['id']: item for item in season_editor.collections(changed)}
        self.assertTrue(parsed['season_ap11']['enabled'])
        self.assertFalse(parsed['season_ap09']['enabled'])

    def test_season_names_are_displayed_with_stable_values(self):
        self.login()
        response = self.client.get('/admin/seasons')
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn('value="season_31"', html)
        self.assertIn('梵高季', html)
        self.assertIn('value="season_32"', html)
        self.assertIn('珍珠季', html)
        self.assertNotIn('value="season_31">season_31', html)

    def test_early_season_labels_and_schedule_data(self):
        text = ("anchors:\n  season_ap01: '2019-04-17T15:00:00'\n"
                "collections:\n- id: season_ap01\n  title: AP01\n  enabled: false\n  select:\n    mode: all\n  events: []\n"
                "- id: seasons\n  title: Seasons\n  enabled: true\n  events:\n  - id: season_01\n    at: '2000-01-01T00:00:00'\n    duration: 1\n")
        changed = season_editor.apply(text, 'select', 'season_01', '2026-12-01T15:00', '2026-12-15T15:00')
        self.assertIn("id: season_01\n    enabled: true\n    at: '2026-12-01T15:00:00'", changed)
        self.assertIn('id: season_ap01\n  title: AP01\n  enabled: true', changed)

    def test_early_season_schedule_updates_shop_window(self):
        text = ("anchors:\n  season_ap02: '2026-10-16T15:00:00'\n"
                "collections:\n- id: season_ap02\n  title: AP02\n  enabled: false\n  select:\n    mode: all\n  events: []\n"
                "- id: seasons\n  title: Seasons\n  enabled: true\n  events:\n"
                "  - id: season_02\n    at: '2000-01-01T00:00:00'\n    duration: 1\n"
                "  - id: season_02_start_shop\n    at: '2000-01-01T00:00:00'\n    duration: 1\n")
        text = text.replace("  - id: season_02_start_shop\n    at: '2000-01-01T00:00:00'\n    duration: 1\n", '')
        changed = season_editor.apply(text, 'select', 'season_02', '2026-12-01T15:00', '2026-12-15T15:00')
        group = next(item for item in season_editor.collections(changed) if item['id'] == 'seasons')
        shop = next(item for item in group['event_details'] if item['id'] == 'season_02_start_shop')
        self.assertEqual(shop['start'].strftime('%Y-%m-%dT%H:%M:%S'), '2026-12-01T15:00:00')
        self.assertEqual(shop['schedule_kind'], '固定时间窗（配置推算）')

    def test_season_selection_enables_main_event_and_exclusively_enables_tasks(self):
        text = ("anchors:\n  season_ap21: '2026-11-27T00:54:00'\n  season_ap22: '2027-01-01T00:00:00'\n"
                "collections:\n- id: season_ap21\n  title: AP21\n  enabled: true\n  events:\n  - id: quest_ap21_fetch_01\n    anchor: season_ap21\n    duration: 99999999\n"
                "- id: season_ap22\n  title: AP22\n  enabled: false\n  events:\n  - id: quest_ap22_fetch_01\n    anchor: season_ap22\n    duration: 99999999\n"
                "- id: seasons\n  title: Seasons\n  enabled: true\n  events:\n"
                "  - id: season_21\n    at: '2026-11-27T00:54:00'\n    duration: 525599\n"
                "  - id: season_22\n    at: '2000-01-01T00:00:00'\n    duration: 1\n")
        enabled = season_editor.apply(text, 'collection', collection='season_ap22', enabled='true')
        groups = {item['id']: item for item in season_editor.collections(enabled)}
        self.assertTrue(groups['season_ap22']['enabled'])
        self.assertFalse(groups['season_ap21']['enabled'])

        selected = season_editor.apply(enabled, 'select', 'season_22', '2027-01-01T00:00', '2027-12-31T00:00')
        seasons = {item['id']: item for item in season_editor.main_windows(selected)}
        self.assertTrue(seasons['season_22']['enabled'])
        self.assertFalse(seasons['season_21']['enabled'])
        self.assertTrue(seasons['season_22']['task_collection_enabled'])
        self.assertFalse(seasons['season_21']['task_collection_enabled'])

        cleared = season_editor.apply(selected, 'clear', 'season_22')
        seasons = {item['id']: item for item in season_editor.main_windows(cleared)}
        self.assertFalse(seasons['season_22']['enabled'])
        self.assertFalse(seasons['season_22']['task_collection_enabled'])

    def test_active_season_event_catalogs_match_server_and_client(self):
        data = Path(__file__).resolve().parent.parent / 'xysky' / 'data'
        season_file = data / 'events' / 'season.yaml'
        server_file = data / 'server' / 'quest_defs.json'
        client_file = data / 'clients' / 'WorldQuestDefs.json'
        if not all(path.is_file() for path in (season_file, server_file, client_file)):
            self.skipTest('Game data directory is not present in this isolated test copy')

        text = season_file.read_text(encoding='utf-8')
        now = datetime.now(timezone.utc)
        active = [item for item in season_editor.main_windows(text)
                  if item['enabled'] is not False and item['collection_enabled']
                  and item['task_collection_enabled'] is not False and item['start'] <= now < item['end']]
        self.assertTrue(active, 'The active game config should define at least one current season')
        server = json.loads(server_file.read_text(encoding='utf-8'))['get_quest_defs']
        client = json.loads(client_file.read_text(encoding='utf-8'))
        server_events = {item.get('scheduled_event'): item for item in server if item.get('scheduled_event')}
        client_ids = {item.get('id') for item in client if item.get('id')}
        groups = {item['id']: item for item in season_editor.collections(text)}
        for season in active:
            group = groups[season['task_collection']]
            self.assertTrue(group['enabled'])
            for event_id in group['events']:
                if not event_id.startswith('quest_'):
                    continue
                client_id = event_id.removeprefix('quest_')
                self.assertIn(client_id, client_ids, f'{event_id} has no client WorldQuestDef')
                self.assertEqual(server_events.get(event_id, {}).get('id'), client_id, f'{event_id} has no server QuestDef mapping')

    def test_disabled_extended_season_events_match_client_and_server_catalogs(self):
        data = Path(__file__).resolve().parent.parent / 'xysky' / 'data'
        paths = (data / 'events' / 'season.yaml', data / 'server' / 'quest_defs.json',
                 data / 'clients' / 'WorldQuestDefs.json')
        if not all(path.is_file() for path in paths):
            self.skipTest('Game data directory is not present in this isolated test copy')
        text = paths[0].read_text(encoding='utf-8')
        server = json.loads(paths[1].read_text(encoding='utf-8'))['get_quest_defs']
        client = json.loads(paths[2].read_text(encoding='utf-8'))
        server_events = {item.get('scheduled_event'): item.get('id') for item in server if item.get('scheduled_event')}
        client_ids = {item.get('id') for item in client if item.get('id')}
        groups = {item['id']: item for item in season_editor.collections(text)}
        expected_counts = {'season_ap31': 19, 'season_ap32': 8, 'season_ap30': 5}
        for group_id, expected_count in expected_counts.items():
            group = groups[group_id]
            self.assertFalse(group['enabled'])
            mapped = [event for event in group['events']
                      if event.startswith('quest_') and event.removeprefix('quest_') in client_ids]
            self.assertEqual(len(mapped), expected_count)
            for event in mapped:
                task_id = event.removeprefix('quest_')
                self.assertEqual(server_events.get(event), task_id)

    def test_season_status_respects_main_event_enabled_flag(self):
        self.login()
        current = datetime.now(timezone.utc)
        season = {
            'id': 'season_21', 'owner': 'seasons', 'enabled': False,
            'collection_enabled': True, 'task_collection_enabled': True,
            'start': current - timedelta(hours=1), 'end': current + timedelta(hours=1),
        }
        with patch('app.season_editor.main_windows', return_value=[season]):
            response = self.client.get('/admin/seasons')
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn('配置推算未生效', html)
        self.assertNotIn('配置推算有效', html)

    def test_season_toggle_and_conflict(self):
        self.login()
        self.client.get('/admin/seasons')
        with self.client.session_transaction() as state:
            token = state['csrf_token']
        with open(self.season) as f:
            original = f.read()
        digest = hashlib.sha256(original.encode()).hexdigest()
        data = {'csrf_token': token, 'season': 'season_ap32', 'enabled': 'false', 'config_hash': digest}
        data = {'csrf_token': token, 'collection': 'season_ap32', 'action': 'collection', 'enabled': 'false', 'config_hash': digest}
        self.assertEqual(self.client.post('/admin/seasons/preview', data=data).status_code, 200)
        with patch('app.subprocess.run', return_value=SimpleNamespace(returncode=0, stdout='')) as systemctl:
            response = self.client.post('/admin/seasons/save', data=data, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn('账号服务已重启并加载新季节', response.get_data(as_text=True))
        systemctl.assert_any_call(['systemctl', 'restart', 'sky-xysky'], capture_output=True, timeout=190)
        systemctl.assert_any_call(['systemctl', 'is-active', '--quiet', 'sky-xysky'], capture_output=True, timeout=5)
        with open(self.season) as f:
            changed = f.read()
        self.assertIn('season_ap32\n  title: Season AP32\n  enabled: false', changed)
        self.assertIn('season_ap31\n  title: Season AP31\n  enabled: true', changed)
        self.client.post('/admin/seasons/save', data={**data, 'collection': 'season_ap31'})
        with open(self.season) as f:
            self.assertEqual(f.read(), changed)

    def test_item_grant_is_idempotent(self):
        self.login()
        self.client.get('/admin/items?search=body')
        with self.client.session_transaction() as state:
            token = state['csrf_token']
        data = {'csrf_token': token, 'user_id': 'user-00', 'item': 'body1'}
        self.assertEqual(self.client.post('/admin/items', data=data).status_code, 302)
        self.assertEqual(self.client.post('/admin/items', data=data).status_code, 302)
        self.assertEqual(self.client.post('/admin/items', data={**data, 'item': 'bad'}).status_code, 400)
        con = sqlite3.connect(self.path)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM item_unlocks WHERE unlock_id='body1'").fetchone()[0], 1)
        con.close()

    def test_outfit_validation_and_concurrency(self):
        self.login()
        self.client.get('/admin/user/user-00')
        with self.client.session_transaction() as state:
            token = state['csrf_token']
        data = {'csrf_token': token, 'outfit_hash': hashlib.sha256(self.outfit.encode()).hexdigest(), **{slot: 1 for slot in self.slots}}
        self.client.post('/admin/user/user-00/outfit', data={**data, 'body': 2})
        self.client.post('/admin/user/user-00/outfit', data={**data, 'body': 1})
        con = sqlite3.connect(self.path)
        outfit = json.loads(con.execute('SELECT outfit_data FROM outfits WHERE user_id=?', ('user-00',)).fetchone()[0])
        self.assertEqual(outfit['body'], {'id': 2, 'tex': 7})
        self.assertEqual(outfit['height'], 0.25)
        con.close()

    def test_height_edit_allows_out_of_range_values_and_checks_concurrency(self):
        self.login()
        page = self.client.get('/admin/user/user-00').get_data(as_text=True)
        self.assertIn('当前身高值：0.25', page)
        token = re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)
        digest = re.search(r'name="height_hash" value="([^"]+)"', page).group(1)
        url = '/admin/user/user-00/height'
        payload = {'csrf_token': token, 'height_hash': digest, 'height': '1000'}
        self.assertEqual(self.client.post(url, data=payload).status_code, 302)
        with sqlite3.connect(self.path) as con:
            outfit = json.loads(con.execute('SELECT outfit_data FROM outfits WHERE user_id=?', ('user-00',)).fetchone()[0])
            self.assertEqual(outfit['height'], 1000)
            self.assertEqual(outfit['scale'], 0.125)
            self.assertEqual(outfit['refreshversion'], 5)
            backups = [name for name in os.listdir(self.temp.name) if name.startswith('sky-admin-height-')]
            self.assertEqual(len(backups), 1)
            self.assertEqual(os.stat(os.path.join(self.temp.name, backups[0])).st_mode & 0o777, 0o600)
        self.assertIn('身高已保存', self.client.post(url, data=payload, follow_redirects=True).get_data(as_text=True))
        page = self.client.get('/admin/user/user-00').get_data(as_text=True)
        digest = re.search(r'name="height_hash" value="([^"]+)"', page).group(1)
        response = self.client.post(url, data={**payload, 'height_hash': digest, 'height': '-1000'})
        self.assertEqual(response.status_code, 302)
        with sqlite3.connect(self.path) as con:
            outfit = json.loads(con.execute('SELECT outfit_data FROM outfits WHERE user_id=?', ('user-00',)).fetchone()[0])
            self.assertEqual(outfit['height'], -1000)
        page = self.client.get('/admin/user/user-00').get_data(as_text=True)
        digest = re.search(r'name="height_hash" value="([^"]+)"', page).group(1)
        payload = {**payload, 'height_hash': digest, 'height': '0.5'}
        self.client.post(url, data={**payload, 'height': '0.75'})
        response = self.client.post(url, data=payload, follow_redirects=True)
        self.assertIn('玩家外观数据已发生变化', response.get_data(as_text=True))
        with sqlite3.connect(self.path) as con:
            self.assertEqual(json.loads(con.execute('SELECT outfit_data FROM outfits WHERE user_id=?', ('user-00',)).fetchone()[0])['height'], 0.75)
        for invalid in ('nan', 'inf', '-inf', '1e309', 'x' * 65):
            self.assertEqual(self.client.post(url, data={**payload, 'height': invalid}).status_code, 400)
        self.assertEqual(self.client.post(url, data={**payload, 'height_hash': ''}).status_code, 400)
        self.assertEqual(self.client.post('/admin/user/user-01/height', data={**payload, 'height': '1'}).status_code, 404)

    def test_height_edit_blocks_live_player_and_allows_edit_after_disconnect(self):
        self.login()
        page = self.client.get('/admin/user/user-00').get_data(as_text=True)
        token = re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)
        digest = re.search(r'name="height_hash" value="([^"]+)"', page).group(1)
        url = '/admin/user/user-00/height'
        payload = {'csrf_token': token, 'height_hash': digest, 'height': '0.75'}
        with sqlite3.connect(self.path) as con:
            con.execute('UPDATE player_status SET is_online=1,joinable=1,last_seen=? WHERE user_id=?',
                        (int(time.time()), 'user-00'))
        response = self.client.post(url, data=payload, follow_redirects=True)
        self.assertIn('请先退出游戏后再修改身高', response.get_data(as_text=True))
        with sqlite3.connect(self.path) as con:
            current = json.loads(con.execute('SELECT outfit_data FROM outfits WHERE user_id=?', ('user-00',)).fetchone()[0])
            self.assertEqual(current['height'], 0.25)
            self.assertEqual(con.execute("SELECT COUNT(*) FROM admin_audit_events WHERE action='height'").fetchone()[0], 0)
            con.execute('UPDATE player_status SET is_online=0,last_seen=0 WHERE user_id=?', ('user-00',))
        self.assertEqual(self.client.post(url, data=payload).status_code, 302)
        with sqlite3.connect(self.path) as con:
            current = json.loads(con.execute('SELECT outfit_data FROM outfits WHERE user_id=?', ('user-00',)).fetchone()[0])
            self.assertEqual(current['height'], 0.75)
            self.assertEqual(current['refreshversion'], 5)

    def test_scale_edit_updates_only_scale_and_checks_concurrency(self):
        self.login()
        page = self.client.get('/admin/user/user-00').get_data(as_text=True)
        self.assertIn('体型值（scale）', page)
        token = re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)
        digest = re.search(r'name="scale_hash" value="([^"]+)"', page).group(1)
        url = '/admin/user/user-00/scale'
        payload = {'csrf_token': token, 'scale_hash': digest, 'scale': '0.05'}
        self.assertEqual(self.client.post(url, data=payload).status_code, 302)
        with sqlite3.connect(self.path) as con:
            outfit = json.loads(con.execute('SELECT outfit_data FROM outfits WHERE user_id=?', ('user-00',)).fetchone()[0])
            self.assertEqual(outfit['scale'], 0.05)
            self.assertEqual(outfit['height'], 0.25)
            self.assertEqual(outfit['refreshversion'], 5)
            backups = [name for name in os.listdir(self.temp.name) if name.startswith('sky-admin-scale-')]
            self.assertEqual(len(backups), 1)
            self.assertEqual(os.stat(os.path.join(self.temp.name, backups[0])).st_mode & 0o777, 0o600)
            audit = con.execute('SELECT action,summary,details_json FROM admin_audit_events WHERE user_id=?', ('user-00',)).fetchone()
            self.assertEqual(audit[:2], ('scale', '管理员修改玩家体型'))
            self.assertEqual(json.loads(audit[2]), {'scale': 0.05})
        stale = self.client.post(url, data=payload, follow_redirects=True)
        self.assertIn('玩家外观数据已发生变化', stale.get_data(as_text=True))
        with sqlite3.connect(self.path) as con:
            self.assertEqual(json.loads(con.execute('SELECT outfit_data FROM outfits WHERE user_id=?', ('user-00',)).fetchone()[0])['scale'], 0.05)
        for invalid in ('nan', 'inf', '-inf', '1e309', '0.1', '-0.1', 'x' * 65):
            self.assertEqual(self.client.post(url, data={**payload, 'scale_hash': digest, 'scale': invalid}).status_code, 400)
        self.assertEqual(self.client.post(url, data={**payload, 'scale_hash': ''}).status_code, 400)
        self.assertEqual(self.client.post('/admin/user/user-01/scale', data={**payload, 'scale': '0.05'}).status_code, 404)

    def test_user_progress_edits_catalog_entries_and_collectible_levels(self):
        self.login()
        self.client.get('/admin/user/user-00')
        url = '/admin/user/user-00/progress'
        with self.client.session_transaction() as state:
            token = state['csrf_token']

        page = self.client.get('/admin/user/user-00?progress_kind=item&progress_query=body1').get_data(as_text=True)
        self.assertIn('body1', page)
        digest = re.search(r'name="progress_hash" value="([^"]+)"', page).group(1)
        item = {'csrf_token': token, 'progress_kind': 'item', 'progress_id': 'body1', 'progress_hash': digest}
        self.assertEqual(self.client.post(url, data={**item, 'action': 'unlock'}).status_code, 302)
        with sqlite3.connect(self.path) as con:
            self.assertEqual(con.execute('SELECT unlock_type,source,ack FROM item_unlocks WHERE user_id=? AND unlock_id=?',
                                         ('user-00', 'body1')).fetchone(), ('outfit', 'admin_panel', 1))
        stale = self.client.post(url, data={**item, 'action': 'remove'}, follow_redirects=True)
        self.assertIn('玩家进度已发生变化', stale.get_data(as_text=True))
        page = self.client.get('/admin/user/user-00?progress_kind=item&progress_query=body1').get_data(as_text=True)
        digest = re.search(r'name="progress_hash" value="([^"]+)"', page).group(1)
        self.assertEqual(self.client.post(url, data={**item, 'progress_hash': digest, 'action': 'remove'}).status_code, 302)
        with sqlite3.connect(self.path) as con:
            self.assertIsNone(con.execute('SELECT 1 FROM item_unlocks WHERE user_id=? AND unlock_id=?',
                                          ('user-00', 'body1')).fetchone())
        self.assertEqual(self.client.post(url, data={**item, 'progress_id': 'not-in-catalog', 'action': 'unlock'}).status_code, 400)

        page = self.client.get('/admin/user/user-00?progress_kind=world&progress_query=dawn_dummy_0').get_data(as_text=True)
        digest = re.search(r'name="progress_hash" value="([^"]+)"', page).group(1)
        world = {'csrf_token': token, 'progress_kind': 'world', 'progress_id': 'dawn_dummy_0', 'progress_hash': digest}
        self.assertEqual(self.client.post(url, data={**world, 'action': 'unlock'}).status_code, 302)
        with sqlite3.connect(self.path) as con:
            self.assertEqual(con.execute('SELECT unlock_type,source,ack FROM world_unlocks WHERE user_id=? AND unlock_id=?',
                                         ('user-00', 'dawn_dummy_0')).fetchone(), ('dummy', 'status_service', 1))
        page = self.client.get('/admin/user/user-00?progress_kind=world&progress_query=dawn_dummy_0').get_data(as_text=True)
        digest = re.search(r'name="progress_hash" value="([^"]+)"', page).group(1)
        self.assertEqual(self.client.post(url, data={**world, 'progress_hash': digest, 'action': 'remove'}).status_code, 302)
        with sqlite3.connect(self.path) as con:
            self.assertIsNone(con.execute('SELECT 1 FROM world_unlocks WHERE user_id=? AND unlock_id=?',
                                          ('user-00', 'dawn_dummy_0')).fetchone())

        with sqlite3.connect(self.path) as con:
            con.execute('INSERT INTO collectibles(user_id,collectible_id,used,carrying,level,permanent_level) VALUES (?,?,?,?,?,?)',
                        ('user-00', 'point', 1, 1, 1, 2))
        page = self.client.get('/admin/user/user-00?progress_kind=collectible&progress_query=point').get_data(as_text=True)
        digest = re.search(r'name="progress_hash" value="([^"]+)"', page).group(1)
        collectible = {'csrf_token': token, 'progress_kind': 'collectible', 'progress_id': 'point',
                       'progress_hash': digest, 'action': 'save_collectible', 'level': '4', 'permanent_level': '3'}
        self.assertEqual(self.client.post(url, data=collectible).status_code, 302)
        with sqlite3.connect(self.path) as con:
            self.assertEqual(con.execute('SELECT used,carrying,level,permanent_level FROM collectibles WHERE user_id=? AND collectible_id=?',
                                         ('user-00', 'point')).fetchone(), (1, 1, 4, 3))
            self.assertEqual(con.execute('SELECT COUNT(*) FROM collectibles WHERE user_id=? AND collectible_id=?',
                                         ('user-01', 'point')).fetchone()[0], 0)
        page = self.client.get('/admin/user/user-00?progress_kind=collectible&progress_query=point').get_data(as_text=True)
        digest = re.search(r'name="progress_hash" value="([^"]+)"', page).group(1)
        collectible['progress_hash'] = digest
        self.assertEqual(self.client.post(url, data={**collectible, 'level': '5'}).status_code, 400)
        self.assertEqual(self.client.post(url, data={**collectible, 'permanent_level': '-1'}).status_code, 400)
        self.assertEqual(self.client.post('/admin/user/missing/progress', data=collectible).status_code, 404)
        backups = [name for name in os.listdir(self.temp.name) if name.startswith('sky-admin-progress-')]
        self.assertEqual(len(backups), 5)
        for name in backups:
            backup = os.path.join(self.temp.name, name)
            self.assertEqual(os.stat(backup).st_mode & 0o777, 0o600)
            with sqlite3.connect(backup) as con:
                self.assertEqual(con.execute('PRAGMA quick_check').fetchall(), [('ok',)])

    def test_currency_concurrency_and_ban(self):
        self.login()
        self.client.get('/admin/user/user-00')
        with self.client.session_transaction() as state:
            token = state['csrf_token']
        fields = {'candles': 2, 'hearts': 3, 'wax': 4, 'season_candle': 5, 'prestige': 6}
        data = {'csrf_token': token, **fields, **{'old_' + k: v for k, v in fields.items()}}
        data['candles'] = 22
        self.assertEqual(self.client.post('/admin/user/user-00/currency', data=data).status_code, 302)
        self.client.post('/admin/user/user-00/currency', data={**data, 'candles': 30})
        con = sqlite3.connect(self.path)
        self.assertEqual(con.execute('SELECT candles FROM currency WHERE user_id=?', ('user-00',)).fetchone()[0], 22)
        self.assertEqual(self.client.post('/admin/user/user-00/ban', data={'csrf_token': token, 'reason': 'test', 'hours': '1'}).status_code, 302)
        infraction = con.execute('SELECT id FROM infractions').fetchone()[0]
        self.assertEqual(self.client.post(f'/admin/user/user-00/unban/{infraction}', data={'csrf_token': token}).status_code, 302)
        self.assertEqual(con.execute('SELECT status FROM infractions').fetchone()[0], 'revoked')
        con.close()

    def test_wing_count_edit_validation_and_concurrency(self):
        url = '/admin/user/user-00/wings'
        self.assertEqual(self.client.post(url, data={'csrf_token': self.csrf(), 'wing_count': 0}).status_code, 302)
        self.login()
        with open(self.map_defs, 'w') as source:
            json.dump({'get_map_defs': [{'type': 'wing_buff', 'name': name} for name in ('l_A', 'l_B', 'l_C', 'l_D')]}, source)
        with sqlite3.connect(self.path) as con:
            con.executemany('INSERT INTO wing_buffs(user_id,name,collected,deposited,deposit_id,last_conversion,collected_at) VALUES (?,?,?,?,?,?,?)', [
                ('user-00', 'l_A', 1, 0, 0, 11, 12),
                ('user-00', 'l_B', 0, 0, 0, 21, 22),
                ('user-00', 'l_C', 1, 1, 99, 31, 32),
                ('user-00', 's_point', 1, 0, 0, 41, 42),
                ('user-01', 'l_A', 1, 0, 0, 51, 52),
            ])
        page = self.client.get('/admin/user/user-00').get_data(as_text=True)
        self.assertIn('<dt>光翼数量</dt><dd>2</dd>', page)
        self.assertIn('max="4" name="wing_count" value="2"', page)
        token = re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)
        digest = re.search(r'name="wing_hash" value="([^"]+)"', page).group(1)
        data = {'csrf_token': token, 'wing_hash': digest, 'wing_count': 4}
        self.assertEqual(self.client.post(url, data={'wing_count': 4}).status_code, 400)
        for value in (-1, '1.5', 'bad'):
            self.assertEqual(self.client.post(url, data={**data, 'wing_count': value}).status_code, 400)
        for digest_value in ('', '无效', 'a' * 65):
            self.assertEqual(self.client.post(url, data={**data, 'wing_hash': digest_value}).status_code, 400)
        self.assertEqual(self.client.post('/admin/user/missing/wings', data=data).status_code, 404)
        self.assertIn('光翼数量须在 0 至 4 之间', self.client.post(url, data={**data, 'wing_count': 5}, follow_redirects=True).get_data(as_text=True))
        self.assertIn('光翼数量已保存为 4', self.client.post(url, data=data, follow_redirects=True).get_data(as_text=True))
        self.assertIn('玩家光翼已发生变化', self.client.post(url, data={**data, 'wing_count': 0}, follow_redirects=True).get_data(as_text=True))
        page = self.client.get('/admin/user/user-00').get_data(as_text=True)
        data['wing_hash'] = re.search(r'name="wing_hash" value="([^"]+)"', page).group(1)
        self.assertIn('光翼数量已保存为 1', self.client.post(url, data={**data, 'wing_count': 1}, follow_redirects=True).get_data(as_text=True))
        with sqlite3.connect(self.path) as con:
            self.assertEqual(con.execute("SELECT name FROM wing_buffs WHERE user_id='user-00' AND collected=1 AND deposited=0").fetchall(), [('s_point',)])
            self.assertEqual(con.execute("SELECT collected,deposited,deposit_id,last_conversion,collected_at FROM wing_buffs WHERE user_id='user-00' AND name='l_C'").fetchone(), (1, 1, 99, 31, 32))
            self.assertEqual(con.execute("SELECT collected,last_conversion,collected_at FROM wing_buffs WHERE user_id='user-01'").fetchone(), (1, 51, 52))
            self.assertEqual(con.execute("SELECT COUNT(*) FROM wing_buffs WHERE user_id='user-00'").fetchone()[0], 5)
        page = self.client.get('/admin/user/user-00').get_data(as_text=True)
        data['wing_hash'] = re.search(r'name="wing_hash" value="([^"]+)"', page).group(1)
        self.assertIn('光翼数量已保存为 0', self.client.post(url, data={**data, 'wing_count': 0}, follow_redirects=True).get_data(as_text=True))
        page = self.client.get('/admin/user/user-00').get_data(as_text=True)
        data['wing_hash'] = re.search(r'name="wing_hash" value="([^"]+)"', page).group(1)
        with open(self.map_defs) as source:
            definitions = json.load(source)
        with open(self.map_defs, 'w') as source:
            json.dump({'get_map_defs': definitions['get_map_defs'] + [{'type': 'wing_buff', 'name': 'l_E'}]}, source)
        self.assertIn('玩家光翼已发生变化', self.client.post(url, data={**data, 'wing_count': 1}, follow_redirects=True).get_data(as_text=True))
        page = self.client.get('/admin/user/user-00').get_data(as_text=True)
        data['wing_hash'] = re.search(r'name="wing_hash" value="([^"]+)"', page).group(1)
        with sqlite3.connect(self.path) as con:
            con.execute("UPDATE wing_buffs SET last_conversion=123 WHERE user_id='user-00' AND name='l_A'")
        self.assertIn('玩家光翼已发生变化', self.client.post(url, data={**data, 'wing_count': 1}, follow_redirects=True).get_data(as_text=True))
        page = self.client.get('/admin/user/user-00').get_data(as_text=True)
        data['wing_hash'] = re.search(r'name="wing_hash" value="([^"]+)"', page).group(1)
        with sqlite3.connect(self.path) as con:
            con.execute("CREATE TRIGGER reject_wing_update BEFORE UPDATE OF collected ON wing_buffs BEGIN SELECT RAISE(ABORT, 'test write failure'); END")
        self.assertEqual(self.client.post(url, data={**data, 'wing_count': 1}).status_code, 503)
        with sqlite3.connect(self.path) as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM wing_buffs WHERE user_id='user-00' AND collected=1 AND deposited=0").fetchone()[0], 0)

    def test_wax_yield_settings_persist_validation_and_backup(self):
        self.assertEqual(self.client.get('/admin/wax-yield').status_code, 302)
        self.login()
        page = self.client.get('/admin/wax-yield')
        self.assertEqual(page.status_code, 200)
        html = page.get_data(as_text=True)
        self.assertIn('value="5"', html)
        self.assertIn('普通烛火拾取倍率已接入', html)
        with self.client.session_transaction() as state:
            token = state['csrf_token']
        for value in ('0', '101', '2.5', 'bad'):
            self.assertEqual(self.client.post('/admin/wax-yield', data={'csrf_token': token, 'multiplier': value}).status_code, 400)
        self.assertEqual(self.client.post('/admin/wax-yield', data={'multiplier': '5'}).status_code, 400)
        response = self.client.post('/admin/wax-yield', data={'csrf_token': token, 'multiplier': '5'}, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn('普通烛火拾取按新倍率结算', response.get_data(as_text=True))
        with open(self.wax_yield_file, encoding='utf-8') as source:
            self.assertEqual(json.load(source), {'multiplier': 5})
        response = self.client.post('/admin/wax-yield', data={'csrf_token': token, 'multiplier': '100'}, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn('value="100"', response.get_data(as_text=True))
        with open(self.wax_yield_file, encoding='utf-8') as source:
            self.assertEqual(json.load(source), {'multiplier': 100})
        backups = [name for name in os.listdir(self.temp.name) if name.startswith('wax_yield.json.backup.')]
        self.assertEqual(len(backups), 1)
        with open(os.path.join(self.temp.name, backups[0]), encoding='utf-8') as source:
            self.assertEqual(json.load(source), {'multiplier': 5})

    def test_restart_service_allowlist(self):
        self.login()
        self.client.get('/admin/')
        with self.client.session_transaction() as state:
            token = state['csrf_token']
        self.assertEqual(self.client.get('/admin/service/sky-xysky/restart').status_code, 200)
        self.assertEqual(self.client.post('/admin/service/other/restart', data={'csrf_token': token}).status_code, 404)
        self.assertEqual(self.client.post('/admin/service/sky-xysky/restart', data={'csrf_token': token}).status_code, 302)

    def test_log_access_and_allowlist(self):
        log = os.path.join(self.temp.name, 'service.log')
        with open(log, 'w', encoding='utf-8') as f:
            f.write('<script>bad</script>\n')
        self.app.config['LOG_FILES'] = {'service': log}
        self.assertEqual(self.client.get('/admin/logs').status_code, 302)
        self.login()
        response = self.client.get('/admin/logs?source=service')
        self.assertEqual(response.status_code, 200)
        self.assertIn('&lt;script&gt;bad&lt;/script&gt;', response.get_data(as_text=True))
        self.assertEqual(self.client.get('/admin/logs?source=../../etc/passwd').status_code, 404)
        self.assertEqual(self.client.get('/admin/logs?source=service&lines=999999').status_code, 400)

    def test_player_timeline_is_authenticated_scoped_and_structured(self):
        self.assertEqual(self.client.get('/admin/user/user-00').status_code, 302)
        self.login()
        self.client.get('/admin/user/user-00')
        with self.client.session_transaction() as state:
            token = state['csrf_token']
        fields = {'candles': 22, 'hearts': 3, 'wax': 4, 'season_candle': 5, 'prestige': 6}
        old = {'candles': 2, 'hearts': 3, 'wax': 4, 'season_candle': 5, 'prestige': 6}
        response = self.client.post('/admin/user/user-00/currency', data={'csrf_token': token, **fields, **{'old_' + key: value for key, value in old.items()}})
        self.assertEqual(response.status_code, 302)
        page = self.client.get('/admin/user/user-00').get_data(as_text=True)
        self.assertIn('管理员变更时间线', page)
        self.assertIn('修改玩家货币', page)
        with sqlite3.connect(self.path) as con:
            rows = con.execute('SELECT actor,action,summary,details_json FROM admin_audit_events WHERE user_id=?', ('user-00',)).fetchall()
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0][1:3], ('currency', '管理员修改玩家货币'))
            self.assertEqual(json.loads(rows[0][3]), {'candles': [2, 22]})
            self.assertEqual(con.execute('SELECT COUNT(*) FROM admin_audit_events WHERE user_id=?', ('user-01',)).fetchone()[0], 0)
        filtered = self.client.get('/admin/user/user-00?audit_type=ban')
        self.assertEqual(filtered.status_code, 200)
        self.assertNotIn('修改玩家货币', filtered.get_data(as_text=True))
        self.assertEqual(self.client.get('/admin/user/user-00?audit_type=unknown').status_code, 400)

    def test_chat_archive_helper_stores_only_allowlisted_fields_and_is_idempotent(self):
        helper = Path(__file__).resolve().parent.parent / 'motd-proxy' / 'archive-chat.py'
        payload = {
            'message_id': '11111111-1111-4111-8111-111111111111',
            'session_token': 'a' * 64,
            'sender_id': 'user-00', 'recipient_id': 'user-01', 'channel': 'friends',
            'level_id': 'Prairie', 'message': '存档测试消息', 'session': 'must-not-be-stored',
        }
        with sqlite3.connect(self.path) as con:
            con.execute('INSERT INTO sessions(session_token,user_id,session_id,created_at,expires_at) VALUES (?,?,?,?,?)',
                        (payload['session_token'], 'user-00', '11111111-1111-4111-8111-111111111112', int(time.time()), int(time.time()) + 3600))
        env = {**os.environ, 'XYSKY_DATABASE': self.path}
        for _ in range(2):
            process = subprocess.Popen([sys.executable, str(helper)], stdin=subprocess.PIPE,
                                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
            _, stderr = process.communicate(json.dumps(payload), timeout=10)
            self.assertEqual(process.returncode, 0, stderr)
        with sqlite3.connect(self.path) as con:
            rows = con.execute('SELECT message_id,sender_id,recipient_id,channel,level_id,message FROM player_chat_archive').fetchall()
            self.assertEqual(rows, [(payload['message_id'], 'user-00', 'user-01', 'friends', 'Prairie', '存档测试消息')])
            columns = {row[1] for row in con.execute('PRAGMA table_info(player_chat_archive)')}
            self.assertNotIn('session', columns)

    def test_chat_message_archive_pages_filters_expires_and_appears_with_report(self):
        now = int(time.time())
        with sqlite3.connect(self.path) as con:
            con.executemany(
                'INSERT INTO player_chat_archive(message_id,sender_id,recipient_id,channel,level_id,message,sent_at,stored_at) '
                'VALUES (?,?,?,?,?,?,?,?)',
                [(f'msg-{index:03}', 'user-00', 'user-01', 'friends', 'Prairie', f'测试消息 {index}',
                  now - index, now - index) for index in range(51)]
                + [('other-player', 'user-01', 'user-00', 'friends', 'Prairie', '另一位玩家消息', now - 1, now - 1),
                   ('expired', 'user-00', 'user-01', 'friends', 'Prairie', '过期消息', now - 30 * 86400 - 1, now - 30 * 86400 - 1),
                   ('boundary', 'user-00', 'user-01', 'friends', 'Prairie', '保留边界消息', now - 30 * 86400 + 10, now - 30 * 86400 + 10)],
            )
            con.execute(
                'INSERT INTO player_reports(reporter_user_id,offender_id,report_type,message,chat_msg,state,created_at) '
                'VALUES (?,?,?,?,?,?,?)',
                ('user-01', 'user-00', 1, '聊天举报', 'msg-000', 'open', now),
            )

        self.assertEqual(self.client.get('/admin/chat-messages').status_code, 302)
        self.login()
        sample_admin_metrics(self.path, now=now)
        filtered = self.client.get('/admin/chat-messages?range=7d&player=user-00')
        self.assertEqual(filtered.status_code, 200)
        html = filtered.get_data(as_text=True)
        self.assertIn('测试消息 0', html)
        self.assertIn('筛选后结果', html)
        self.assertNotIn('另一位玩家消息', html)
        self.assertNotIn('过期消息', html)
        self.assertNotIn('保留边界消息', html)
        self.assertIn('第 1 / 2 页', html)
        retained = self.client.get('/admin/chat-messages?range=all&player=user-00&page=2').get_data(as_text=True)
        self.assertIn('保留边界消息', retained)
        self.assertEqual(self.client.get('/admin/chat-messages?range=unknown').status_code, 400)

        reports = self.client.get('/admin/reports').get_data(as_text=True)
        self.assertIn('被举报玩家近期消息', reports)
        self.assertIn('举报引用消息', reports)
        self.assertIn('测试消息 0', reports)
        with sqlite3.connect(self.path) as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM player_chat_archive WHERE message_id='expired'").fetchone()[0], 0)
            self.assertEqual(con.execute("SELECT COUNT(*) FROM player_chat_archive WHERE message_id='boundary'").fetchone()[0], 1)

    def test_metric_sampler_is_idempotent_aggregated_and_trend_api_is_read_only(self):
        self.assertEqual(self.client.get('/admin/trends').status_code, 302)
        now = int(time.time())
        sample_admin_metrics(self.path, now=now - 300)
        with sqlite3.connect(self.path) as con:
            con.execute('UPDATE currency SET wax=wax+7 WHERE user_id=?', ('user-00',))
        sample_admin_metrics(self.path, now=now - 299)
        sample_admin_metrics(self.path, now=now)
        with sqlite3.connect(self.path) as con:
            self.assertEqual(con.execute('SELECT COUNT(*) FROM admin_metric_samples').fetchone()[0], 2)
            old = now - 100 * 86400
            con.execute('INSERT INTO admin_metric_samples VALUES (?,?,?,?,?,?,?)', (old, 1, 0, 1, 1, 1, 1))
            con.executemany(
                'INSERT INTO admin_audit_events(user_id,actor,action,summary,details_json,created_at) VALUES (?,?,?,?,?,?)',
                [('user-00', 'admin', 'currency', 'old event', '{}', now - 31 * 86400),
                 ('user-00', 'admin', 'currency', 'recent event', '{}', now - 29 * 86400)],
            )
        sample_admin_metrics(self.path, now=now)
        with sqlite3.connect(self.path) as con:
            self.assertEqual(con.execute('SELECT COUNT(*) FROM admin_metric_samples').fetchone()[0], 2)
            self.assertEqual(con.execute('SELECT summary FROM admin_audit_events').fetchall(), [('recent event',)])
        self.login()
        response = self.client.get('/admin/api/trends?range=24h')
        self.assertEqual(response.status_code, 200)
        points = response.get_json()['points']
        self.assertEqual(len(points), 2)
        self.assertIn('online_count', points[-1])
        self.assertIn('wax_total', points[-1])
        self.assertNotIn('user_id', response.get_data(as_text=True))
        self.assertEqual(self.client.get('/admin/api/trends?range=all').status_code, 400)
        self.assertEqual(self.client.get('/admin/trends').status_code, 200)

    def test_database_is_read_only(self):
        with self.app.test_request_context():
            self.app.preprocess_request()
            con = sqlite3.connect(f'file:{self.path}?mode=ro', uri=True)
            with self.assertRaises(sqlite3.OperationalError):
                con.execute("UPDATE users SET username='changed'")
            con.close()
        self.login()
        self.assertEqual(self.client.post('/admin/user/user-00').status_code, 400)
        con = sqlite3.connect(self.path)
        self.assertEqual(con.execute('SELECT username FROM users WHERE user_id=?', ('user-00',)).fetchone()[0], '<script>test</script>')
        con.close()

    def test_new_player_bundle_toggle_and_registration_trigger(self):
        self.login()
        page = self.client.get('/admin/items')
        self.assertEqual(page.status_code, 200)
        self.assertIn('开启新注册玩家一键满级白鸟套', page.get_data(as_text=True))
        self.assertNotIn('name="enabled" value="1" checked', page.get_data(as_text=True))
        self.assertEqual(self.client.post('/admin/items', data={
            'csrf_token': self.csrf(), 'action': 'new_player_bundle',
        }).status_code, 302)
        with sqlite3.connect(self.path) as con:
            con.execute('INSERT INTO users VALUES (?, ?, ?, ?, ?, ?, ?)',
                        ('new-off', '关闭测试', 'new-off@example.test', 'device', '0.35.1', 1800000000, 1800000000))
            self.assertEqual(con.execute('SELECT COUNT(*) FROM item_unlocks WHERE user_id=?', ('new-off',)).fetchone()[0], 0)

        self.assertEqual(self.client.post('/admin/items', data={
            'csrf_token': self.csrf(), 'action': 'new_player_bundle', 'enabled': '1',
        }).status_code, 302)
        with sqlite3.connect(self.path) as con:
            self.assertEqual(con.execute('SELECT enabled FROM new_player_bundle_settings WHERE id=1').fetchone()[0], 1)
            self.assertEqual(con.execute('SELECT COUNT(*) FROM item_unlocks WHERE user_id=?', ('user-00',)).fetchone()[0], 1)
            con.execute('INSERT INTO users VALUES (?, ?, ?, ?, ?, ?, ?)',
                        ('new-on', '开启测试', 'new-on@example.test', 'device', '0.35.1', 1800000001, 1800000001))
            for table in ('item_unlocks', 'world_unlocks', 'wing_buffs', 'collectibles'):
                self.assertGreater(con.execute(f'SELECT COUNT(*) FROM {table} WHERE user_id=?', ('new-on',)).fetchone()[0], 0)
            levels = dict(con.execute('SELECT collectible_id,level FROM collectibles WHERE user_id=?', ('new-on',)))
            self.assertEqual(levels, {'point': 4, 'come': 4})
            outfit = json.loads(self.outfit)
            con.execute('INSERT INTO outfits VALUES (?, ?, ?)', ('new-on', json.dumps(outfit), 1800000001))
            current = json.loads(con.execute('SELECT outfit_data FROM outfits WHERE user_id=?', ('new-on',)).fetchone()[0])
            self.assertEqual(current['hair']['id'], 298050356)
            self.assertEqual(current['mask']['id'], 570479295)
            con.execute('UPDATE outfits SET outfit_data=? WHERE user_id=?', (self.outfit, 'new-on'))
            con.execute('INSERT OR IGNORE INTO users VALUES (?, ?, ?, ?, ?, ?, ?)',
                        ('new-on', '开启测试', 'new-on@example.test', 'device', '0.35.1', 1800000001, 1800000001))
            current = json.loads(con.execute('SELECT outfit_data FROM outfits WHERE user_id=?', ('new-on',)).fetchone()[0])
            self.assertEqual(current['hair']['id'], 1)
            self.assertEqual(current['mask']['id'], 1)
            self.assertEqual(con.execute('SELECT COUNT(*) FROM item_unlocks WHERE user_id=?', ('new-on',)).fetchone()[0], 22)

        self.assertEqual(self.client.post('/admin/items', data={
            'csrf_token': self.csrf(), 'action': 'new_player_bundle',
        }).status_code, 302)
        with sqlite3.connect(self.path) as con:
            self.assertEqual(con.execute('SELECT enabled FROM new_player_bundle_settings WHERE id=1').fetchone()[0], 0)
            con.execute('INSERT INTO users VALUES (?, ?, ?, ?, ?, ?, ?)',
                        ('new-off-again', '关闭测试2', 'new-off2@example.test', 'device', '0.35.1', 1800000002, 1800000002))
            self.assertEqual(con.execute('SELECT COUNT(*) FROM item_unlocks WHERE user_id=?', ('new-off-again',)).fetchone()[0], 0)
        self.assertEqual(self.client.get('/admin/items').status_code, 200)

    def test_apply_unlocks_confirm_and_idempotent(self):
        url = '/admin/user/user-00/apply_unlocks'
        with sqlite3.connect(self.path) as con:
            con.execute('PRAGMA journal_mode=WAL')
            con.execute("INSERT INTO collectibles(user_id,collectible_id,used,level,permanent_level) VALUES ('user-00','point',1,2,5)")
            con.execute("INSERT INTO wing_buffs(user_id,name,collected,deposited) VALUES ('user-00','s_point',0,1)")
        self.assertEqual(self.client.post(url, data={'csrf_token': self.csrf(), 'confirm': 'yes'}).status_code, 302)
        self.login()
        page = self.client.get('/admin/user/user-00')
        self.assertIn('一键解锁物品进度', page.get_data(as_text=True))
        with self.client.session_transaction() as state:
            token = state['csrf_token']
        self.assertEqual(self.client.post(url, data={'confirm': 'yes'}).status_code, 400)
        self.assertIn('请先勾选确认', self.client.post(url, data={'csrf_token': token}, follow_redirects=True).get_data(as_text=True))
        data = {'csrf_token': token, 'confirm': 'yes'}
        self.assertEqual(self.client.post('/admin/user/missing/apply_unlocks', data=data).status_code, 404)
        with patch('app.tempfile.mkstemp', side_effect=OSError('test backup failure')):
            self.assertIn('未提交修改', self.client.post(url, data=data, follow_redirects=True).get_data(as_text=True))
        with sqlite3.connect(self.path) as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM item_unlocks WHERE unlock_type='outfit'").fetchone()[0], 0)
        self.assertIn('共补齐或提升 31 条记录', self.client.post(url, data=data, follow_redirects=True).get_data(as_text=True))
        self.assertIn('无需重复解锁', self.client.post(url, data=data, follow_redirects=True).get_data(as_text=True))
        with sqlite3.connect(self.path) as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM item_unlocks WHERE unlock_type='outfit' AND source='spirit_unlock'").fetchone()[0], 22)
            self.assertEqual(con.execute("SELECT COUNT(*) FROM world_unlocks WHERE source='status_service'").fetchone()[0], 5)
            self.assertEqual(con.execute("SELECT COUNT(*) FROM world_unlocks WHERE unlock_id='first_loaded_NewMap'").fetchone()[0], 1)
            self.assertEqual(con.execute("SELECT COUNT(*) FROM world_unlocks WHERE unlock_id='first_loaded_Credits'").fetchone()[0], 0)
            self.assertEqual(con.execute("SELECT COUNT(*) FROM wing_buffs WHERE collected=1 AND deposited=0").fetchone()[0], 2)
            self.assertEqual(con.execute("SELECT collected,deposited FROM wing_buffs WHERE name='s_point'").fetchone(), (0, 1))
            self.assertEqual(con.execute("SELECT used,level,permanent_level FROM collectibles WHERE collectible_id='point'").fetchone(), (1, 4, 5))
            self.assertEqual(con.execute("SELECT level,permanent_level FROM collectibles WHERE collectible_id='come'").fetchone(), (4, 4))
            for table in ('item_unlocks', 'world_unlocks', 'wing_buffs', 'collectibles'):
                self.assertEqual(con.execute(f'SELECT DISTINCT user_id FROM {table}').fetchall(), [('user-00',)])
        backups = [name for name in os.listdir(self.temp.name) if name.startswith('sky-admin-unlock-') and name.endswith('.sqlite3')]
        self.assertEqual(len(backups), 1)
        backup = os.path.join(self.temp.name, backups[0])
        self.assertEqual(os.stat(backup).st_mode & 0o777, 0o600)
        with sqlite3.connect(backup) as con:
            self.assertEqual(con.execute('PRAGMA quick_check').fetchall(), [('ok',)])
            self.assertEqual(con.execute('SELECT COUNT(*) FROM world_unlocks').fetchone()[0], 0)


if __name__ == '__main__':
    unittest.main()
