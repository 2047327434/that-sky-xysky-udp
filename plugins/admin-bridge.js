'use strict';

const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const secretFile = process.env.ADMIN_BRIDGE_SECRET_FILE || '/opt/xysky/data/server/admin_bridge.json';
const chatArchiveFile = process.env.CHAT_ARCHIVE_DB || '/opt/xysky-admin/state/chat_archive.db';
const behaviorWatchFile = process.env.BEHAVIOR_DB || '/opt/xysky-admin/state/behavior_watch.db';
const moderationTermsFile = process.env.MODERATION_TERMS_FILE || '/opt/xysky-admin/moderation_terms.json';
const SYSTEM_BROADCAST_USER_ID = process.env.SYSTEM_BROADCAST_USER_ID || '00000000-0000-0000-0000-000000000001';
let ChatDatabaseSync = null;
try { ({ DatabaseSync: ChatDatabaseSync } = require('node:sqlite')); } catch {}
const files = new Set(['motd.json', 'build_version.json', 'shop.json', 'generic_shops.json', 'currency_defs.json', 'event_currency_defs.json', 'quest_defs.json', 'buff_defs.json', 'consumable_defs.json', 'relationship_abilities.json', 'pickup_definitions.json', 'pickup_emitters.generated.json', 'pickup_emitter_overrides.json', 'reward_rotation_defs.json', 'vote_groups.json', 'wax_yield.json']);
const writes = new Set(['username', 'currency', 'unlock', 'unlock-ack', 'consumable', 'buff', 'outfit-save', 'collectible-set', 'wing-set', 'userdata-save', 'friend-operation', 'social-comments', 'social-state', 'progress-operation', 'unlock-batch', 'session-revoke-all', 'session-delete', 'behavior-flag', 'magic-send', 'message-send', 'message-broadcast', 'message-update', 'message-delete', 'infraction-create', 'infraction-revoke', 'quest-update', 'quest-reset', 'quest-collect', 'quest-expire', 'quest-fail-dailies', 'player-tasks-reset', 'player-tasks-expire', 'season-progress', 'daily-config', 'daily-refresh', 'event-write', 'event-reload', 'static-write', 'ws-send', 'ws-broadcast', 'system-send', 'system-broadcast', 'height-set', 'grant-currency-all', 'grant-spells-all']);

function string(value, name, max = 256, optional = false) {
  if (optional && (value === undefined || value === null || value === '')) return '';
  if (typeof value !== 'string' || !value.trim() || value.length > max) throw new Error(`${name} 格式无效`);
  return value.trim();
}
function number(value, min = Number.MIN_SAFE_INTEGER, max = Number.MAX_SAFE_INTEGER) {
  const result = Number(value);
  if (!Number.isFinite(result) || result < min || result > max) throw new Error('数值超出允许范围');
  return result;
}

function integer(value, name, min = 0, max = Number.MAX_SAFE_INTEGER) {
  if (typeof value !== 'number' || !Number.isSafeInteger(value) || value < min || value > max) throw new Error(`${name} 必须是 ${min} 至 ${max} 的整数`);
  return value;
}
function object(value, name) {
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error(`${name} 必须是对象`);
  return value;
}
function list(value, name) {
  if (!Array.isArray(value) || value.length > 200) throw new Error(`${name} 必须是数组（最多 200 项）`);
  return value;
}
function boolean(value, name) {
  if (typeof value !== 'boolean') throw new Error(`${name} 必须是布尔值`);
  return value;
}
function authorize(req) {
  try {
    const expected = JSON.parse(fs.readFileSync(secretFile, 'utf8')).secret;
    const received = req.headers['x-admin-bridge-secret'];
    if (typeof expected !== 'string' || expected.length < 32 || typeof received !== 'string') return false;
    const a = Buffer.from(expected); const b = Buffer.from(received);
    return a.length === b.length && crypto.timingSafeEqual(a, b);
  } catch { return false; }
}
function publicUser(row) {
  if (!row) return null;
  const keys = ['user_id', 'username', 'created_at', 'last_login', 'login_type', 'device_name', 'client_version', 'client_changelist', 'user_group', 'badge', 'tos_version', 'steam_name'];
  return Object.fromEntries(keys.filter(key => row[key] !== undefined).map(key => [key, row[key]]));
}
function availableMemoryMb() {
  try {
    const match = /MemAvailable:\s+(\d+)/.exec(fs.readFileSync('/proc/meminfo', 'utf8'));
    return match ? Math.floor(Number(match[1]) / 1024) : null;
  } catch { return null; }
}
function batchWindow(b, total) {
  const raw = Math.max(0, Math.trunc(number(b.offset ?? 0, 0, 1000000)));
  const limit = Math.trunc(number(b.limit ?? total, 1, 50));
  const offset = Math.min(total, raw);
  return { offset, limit, end: Math.min(total, offset + limit) };
}
function pagination(b) { return { limit: integer(b.limit ?? 50, 'limit', 1, 200), offset: integer(b.offset ?? 0, 'offset', 0, 1000000) }; }

function normalizeModerationRaw(value) {
  return String(value == null ? '' : value).normalize('NFKC').toLowerCase()
    .replace(/[\u200b-\u200f\u202a-\u202e\ufeff]/g, '');
}

function normalizeModeration(value) {
  return normalizeModerationRaw(value).replace(/[\s\p{P}\p{S}_]+/gu, '');
}

function escapeRegExp(value) {
  return value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

function moderationTermMatches(term, raw, compact) {
  if (!term.normalized) return false;
  if (term.match_mode === 'latin') {
    return new RegExp(`(?<![a-z0-9])${escapeRegExp(term.normalized)}(?![a-z0-9])`).test(raw);
  }
  return compact.includes(term.normalized);
}

function readModerationTerms() {
  const data = JSON.parse(fs.readFileSync(moderationTermsFile, 'utf8'));
  const rows = Array.isArray(data) ? data : (Array.isArray(data.terms) ? data.terms : []);
  return rows.filter(row => row && typeof row.term === 'string' && row.term.trim()
    && ['P0', 'P1', 'P2'].includes(row.severity));
}

function decorateQuest(row) {
  if (!row) return row;
  const out = { ...row };
  let stats = {};
  try { stats = row.stats ? JSON.parse(row.stats) : {}; } catch {}
  out.statsParsed = stats;
  const requirements = Array.isArray(stats.completion_requirements) ? stats.completion_requirements : [];
  out.completion = requirements.map(r => `${r.stat_type}=${r.value}`).join(', ');
  return out;
}

module.exports = {
  name: 'admin-bridge', version: '2.2.0',
  init(api) {
    const db = api.db;
    const uid = b => string(b.userId, '玩家 ID', 128);
    let behaviorDb = null;
    if (ChatDatabaseSync) {
      try {
        fs.mkdirSync(path.dirname(behaviorWatchFile), { recursive: true, mode: 0o700 });
        behaviorDb = new ChatDatabaseSync(behaviorWatchFile);
        behaviorDb.exec('PRAGMA journal_mode=DELETE');
        behaviorDb.exec('PRAGMA busy_timeout=3000');
        behaviorDb.exec('CREATE TABLE IF NOT EXISTS behavior_events (event_id INTEGER PRIMARY KEY AUTOINCREMENT, player_id TEXT NOT NULL, category TEXT NOT NULL, severity TEXT NOT NULL, weight INTEGER NOT NULL, detail TEXT NOT NULL DEFAULT \'\', occurred_at INTEGER NOT NULL)');
        behaviorDb.exec('CREATE INDEX IF NOT EXISTS idx_behavior_events_player ON behavior_events(player_id, occurred_at DESC)');
        behaviorDb.exec('CREATE TABLE IF NOT EXISTS behavior_cases (case_id INTEGER PRIMARY KEY AUTOINCREMENT, player_id TEXT NOT NULL UNIQUE, status TEXT NOT NULL DEFAULT \'pending\', risk_level TEXT NOT NULL DEFAULT \'P2\', score INTEGER NOT NULL DEFAULT 0, event_count INTEGER NOT NULL DEFAULT 0, first_seen_at INTEGER NOT NULL, last_seen_at INTEGER NOT NULL, claimed_by TEXT, claimed_at INTEGER, claim_expires_at INTEGER, resolved_by TEXT, resolved_at INTEGER, resolution TEXT, note TEXT)');
        fs.chmodSync(behaviorWatchFile, 0o600);
      } catch (error) {
        behaviorDb = null;
        api.logger.warn('admin-bridge behavior store unavailable: ' + error.message);
      }
    }
    let chatArchive = null;
    let chatArchiveCleanupAt = 0;
    if (ChatDatabaseSync) {
      try {
        fs.mkdirSync(path.dirname(chatArchiveFile), { recursive: true, mode: 0o700 });
        chatArchive = new ChatDatabaseSync(chatArchiveFile);
        chatArchive.exec('PRAGMA journal_mode=DELETE');
        chatArchive.exec('PRAGMA busy_timeout=3000');
        chatArchive.exec('CREATE TABLE IF NOT EXISTS chat_archive (message_id TEXT PRIMARY KEY, sender_id TEXT NOT NULL, recipient_id TEXT NOT NULL DEFAULT \'\', channel TEXT, level_id TEXT, message TEXT NOT NULL, sent_at INTEGER NOT NULL, stored_at INTEGER NOT NULL)');
        chatArchive.exec('CREATE INDEX IF NOT EXISTS idx_chat_archive_time ON chat_archive(sent_at DESC, message_id DESC)');
        chatArchive.exec('CREATE INDEX IF NOT EXISTS idx_chat_archive_sender_time ON chat_archive(sender_id, sent_at DESC, message_id DESC)');
        chatArchive.exec('CREATE INDEX IF NOT EXISTS idx_chat_archive_recipient_time ON chat_archive(recipient_id, sent_at DESC, message_id DESC)');
        chatArchive.exec('CREATE TABLE IF NOT EXISTS moderation_terms (term_id INTEGER PRIMARY KEY AUTOINCREMENT, term TEXT NOT NULL UNIQUE, normalized TEXT NOT NULL, category TEXT NOT NULL, severity TEXT NOT NULL, match_mode TEXT NOT NULL DEFAULT \'contains\', enabled INTEGER NOT NULL DEFAULT 1, created_at INTEGER NOT NULL)');
        chatArchive.exec('CREATE INDEX IF NOT EXISTS idx_moderation_terms_normalized ON moderation_terms(normalized)');
        chatArchive.exec('CREATE TABLE IF NOT EXISTS moderation_hits (hit_id INTEGER PRIMARY KEY AUTOINCREMENT, message_id TEXT NOT NULL, sender_id TEXT NOT NULL, recipient_id TEXT, channel TEXT, level_id TEXT, message TEXT NOT NULL, sent_at INTEGER NOT NULL, term_id INTEGER NOT NULL, matched_term TEXT NOT NULL, category TEXT NOT NULL, severity TEXT NOT NULL, created_at INTEGER NOT NULL, UNIQUE(message_id, term_id))');
        chatArchive.exec('CREATE INDEX IF NOT EXISTS idx_moderation_hits_sender_time ON moderation_hits(sender_id, sent_at DESC, hit_id DESC)');
        chatArchive.exec('CREATE INDEX IF NOT EXISTS idx_moderation_hits_message ON moderation_hits(message_id)');
        chatArchive.exec('CREATE TABLE IF NOT EXISTS moderation_cases (case_id INTEGER PRIMARY KEY AUTOINCREMENT, player_id TEXT NOT NULL UNIQUE, status TEXT NOT NULL DEFAULT \'pending\', max_severity TEXT NOT NULL DEFAULT \'P2\', hit_count INTEGER NOT NULL DEFAULT 0, first_hit_at INTEGER NOT NULL, last_hit_at INTEGER NOT NULL, claimed_by TEXT, claimed_at INTEGER, claim_expires_at INTEGER, resolved_by TEXT, resolved_at INTEGER, resolution TEXT, ban_until INTEGER, note TEXT)');
        chatArchive.exec('CREATE INDEX IF NOT EXISTS idx_moderation_cases_status ON moderation_cases(status, last_hit_at DESC)');
        chatArchive.exec('CREATE INDEX IF NOT EXISTS idx_moderation_cases_severity ON moderation_cases(max_severity, last_hit_at DESC)');
        fs.chmodSync(chatArchiveFile, 0o600);
        const now = Math.floor(Date.now() / 1000);
        chatArchive.prepare('DELETE FROM chat_archive WHERE sent_at<?').run(now - 30 * 86400);
        chatArchive.prepare('DELETE FROM moderation_hits WHERE sent_at<?').run(now - 30 * 86400);
        chatArchive.prepare('DELETE FROM moderation_cases WHERE last_hit_at<?').run(now - 30 * 86400);
        api.logger.info(`admin-bridge chat archive enabled file=${chatArchiveFile}`);
      } catch (error) {
        chatArchive = null;
        api.logger.warn('admin-bridge chat archive unavailable: ' + error.message);
      }
    } else {
      api.logger.warn('admin-bridge chat archive unavailable: node:sqlite is not supported');
    }
    if (chatArchive) {
      const insertChat = chatArchive.prepare('INSERT OR IGNORE INTO chat_archive(message_id,sender_id,recipient_id,channel,level_id,message,sent_at,stored_at) VALUES (?,?,?,?,?,?,?,?)');
      const insertTerm = chatArchive.prepare('INSERT OR IGNORE INTO moderation_terms(term,normalized,category,severity,match_mode,enabled,created_at) VALUES (?,?,?,?,?,1,?)');
      try {
        const definitions = readModerationTerms();
        const now = Math.floor(Date.now() / 1000);
        for (const row of definitions) {
          const term = String(row.term).trim();
          const matchMode = row.match_mode || row.matchMode || (/^[a-z0-9+#]+$/i.test(term) ? 'latin' : 'contains');
          insertTerm.run(term.slice(0, 128), normalizeModeration(term), String(row.category || 'other').slice(0, 32), row.severity, matchMode, now);
        }
        api.logger.info(`admin-bridge moderation terms loaded file=${moderationTermsFile} count=${definitions.length}`);
      } catch (error) {
        api.logger.warn('admin-bridge moderation terms unavailable: ' + error.message);
      }
      const moderationTerms = chatArchive.prepare('SELECT term_id,term,normalized,category,severity,match_mode FROM moderation_terms WHERE enabled=1').all();
      const insertHit = chatArchive.prepare('INSERT OR IGNORE INTO moderation_hits(message_id,sender_id,recipient_id,channel,level_id,message,sent_at,term_id,matched_term,category,severity,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)');
      const upsertCase = chatArchive.prepare(`INSERT INTO moderation_cases(player_id,status,max_severity,hit_count,first_hit_at,last_hit_at) VALUES (?, 'pending', ?, 1, ?, ?) ON CONFLICT(player_id) DO UPDATE SET max_severity=CASE WHEN moderation_cases.max_severity='P0' OR excluded.max_severity='P0' THEN 'P0' WHEN moderation_cases.max_severity='P1' OR excluded.max_severity='P1' THEN 'P1' ELSE 'P2' END, hit_count=moderation_cases.hit_count+1, last_hit_at=MAX(moderation_cases.last_hit_at,excluded.last_hit_at), status=CASE WHEN moderation_cases.status IN ('resolved','dismissed') THEN 'pending' ELSE moderation_cases.status END, claimed_by=CASE WHEN moderation_cases.status IN ('resolved','dismissed') THEN NULL ELSE moderation_cases.claimed_by END, claimed_at=CASE WHEN moderation_cases.status IN ('resolved','dismissed') THEN NULL ELSE moderation_cases.claimed_at END, claim_expires_at=CASE WHEN moderation_cases.status IN ('resolved','dismissed') THEN NULL ELSE moderation_cases.claim_expires_at END`);
      const pruneChats = chatArchive.prepare('DELETE FROM chat_archive WHERE sent_at<?');
      const pruneHits = chatArchive.prepare('DELETE FROM moderation_hits WHERE sent_at<?');
      const pruneCases = chatArchive.prepare('DELETE FROM moderation_cases WHERE last_hit_at<?');
      const pruneModeration = now => {
        try {
          const cutoff = now - 30 * 86400;
          pruneChats.run(cutoff);
          pruneHits.run(cutoff);
          pruneCases.run(cutoff);
          chatArchiveCleanupAt = now;
        } catch (error) {
          api.logger.warn('admin-bridge chat archive prune failed: ' + error.message);
        }
      };
      const recordModeration = (record) => {
        if (!moderationTerms.length) return;
        const raw = normalizeModerationRaw(record.message);
        const compact = normalizeModeration(record.message);
        const matches = moderationTerms.filter(term => moderationTermMatches(term, raw, compact));
        if (!matches.length) return;
        chatArchive.exec('BEGIN IMMEDIATE');
        try {
          for (const term of matches) {
            const result = insertHit.run(record.messageId, record.sender, record.recipient, record.channel,
              record.level, record.message, record.sentAt, term.term_id, term.term, term.category, term.severity, record.sentAt);
            if (result.changes) upsertCase.run(record.sender, term.severity, record.sentAt, record.sentAt);
          }
          chatArchive.exec('COMMIT');
        } catch (error) {
          try { chatArchive.exec('ROLLBACK'); } catch {}
          api.logger.warn('admin-bridge moderation write failed: ' + error.message);
        }
      };
      const backfillModeration = () => {
        try {
          const cutoff = Math.floor(Date.now() / 1000) - 30 * 86400;
          const rows = chatArchive.prepare('SELECT c.message_id,c.sender_id,c.recipient_id,c.channel,c.level_id,c.message,c.sent_at FROM chat_archive c WHERE c.sent_at>=? AND NOT EXISTS (SELECT 1 FROM moderation_hits h WHERE h.message_id=c.message_id)').all(cutoff);
          for (const row of rows) recordModeration({ messageId: row.message_id, sender: row.sender_id, recipient: row.recipient_id, channel: row.channel, level: row.level_id, message: row.message, sentAt: row.sent_at });
          if (rows.length) api.logger.info(`admin-bridge moderation backfill scanned=${rows.length}`);
        } catch (error) {
          api.logger.warn('admin-bridge moderation backfill failed: ' + error.message);
        }
      };
      const pruneTimer = setInterval(() => pruneModeration(Math.floor(Date.now() / 1000)), 6 * 3600 * 1000);
      pruneTimer.unref?.();
      setTimeout(backfillModeration, 1000).unref?.();
      api.on('onPlayerChat', async event => {
        try {
          const text = String(event.getMessage() || '').trim();
          const sender = String(event.userId || '').slice(0, 128);
          if (!text || !sender || /^[\\/／]指令/.test(text)) return;
          const body = event.body || event.req?.body || {};
          const recipient = String(body.user || body.to_user_id || body.toUserId || sender).slice(0, 128);
          const channel = String(event.getChannel() || '').slice(0, 64) || null;
          const level = String(event.getLevelId() == null ? '' : event.getLevelId()).slice(0, 64) || null;
          const messageId = String(body.msg_id || body.msgId || crypto.randomUUID()).slice(0, 128);
          const now = Math.floor(Date.now() / 1000);
          insertChat.run(messageId, sender, recipient, channel, level, text.slice(0, 8192), now, now);
          recordModeration({ messageId, sender, recipient, channel, level, message: text.slice(0, 8192), sentAt: now });
          if (now - chatArchiveCleanupAt >= 3600) pruneModeration(now);
        } catch (error) {
          api.logger.warn('admin-bridge chat archive write failed: ' + error.message);
        }
      }, { priority: 1 });
    }
    async function userExists(id) {
      if (!await db.userRepository.getUser(id)) throw new Error('玩家不存在');
      return id;
    }
    async function sendMessage(b, to, messageId) {
      const subject = string(b.subject, '标题', 120);
      const content = string(b.body, '正文', 4000);
      const now = Math.floor(Date.now() / 1000);
      const expiry = integer(b.expiresAt ?? now + 30 * 86400, '过期时间', now + 1);
      const attachments = b.attachments === undefined ? [] : list(b.attachments, '附件');
      const properties = b.properties === undefined ? {} : object(b.properties, '消息属性');
      if (await db.messageRepository.getMessage(messageId, to)) return false;
      await db.messageRepository.adminInsertMessage(messageId, to, 'system', subject, content, 'update', now, expiry, JSON.stringify(attachments), JSON.stringify(properties));
      return true;
    }
    const handlers = {
      health: async () => ({ version: '2.1.0', repositories: Object.keys(db), staticFiles: [...files], events: ['onPlayerChat', 'onPlayerConnect', 'onPlayerDisconnect'] }),
      'behavior-player': async b => {
        const id = await userExists(uid(b));
        if (!behaviorDb) throw new Error('行为库不可用');
        const now = Math.floor(Date.now() / 1000);
        const cutoff = now - 7 * 86400;
        const categories = behaviorDb.prepare('SELECT category,severity,COUNT(*) AS count,SUM(weight) AS weight,MAX(occurred_at) AS last_at FROM behavior_events WHERE player_id=? AND occurred_at>=? GROUP BY category,severity ORDER BY weight DESC').all(id, cutoff);
        const events = behaviorDb.prepare('SELECT category,severity,weight,detail,occurred_at FROM behavior_events WHERE player_id=? AND occurred_at>=? ORDER BY occurred_at DESC, event_id DESC LIMIT 30').all(id, cutoff);
        const caseRow = behaviorDb.prepare('SELECT * FROM behavior_cases WHERE player_id=?').get(id) || null;
        return { available: true, playerId: id, windowDays: 7, case: caseRow, categories, events };
      },
      'behavior-flag': async b => {
        const id = await userExists(uid(b));
        if (!behaviorDb) throw new Error('行为库不可用');
        const note = string(b.note, '标记说明', 300);
        const now = Math.floor(Date.now() / 1000);
        behaviorDb.exec('BEGIN IMMEDIATE');
        try {
          behaviorDb.prepare('INSERT INTO behavior_events(player_id,category,severity,weight,detail,occurred_at) VALUES (?,?,?,?,?,?)')
            .run(id, 'manual_flag', 'P0', 30, note, now);
          behaviorDb.prepare(`INSERT INTO behavior_cases(player_id,status,risk_level,score,event_count,first_seen_at,last_seen_at)
            VALUES (?, 'pending', 'P0', 30, 1, ?, ?)
            ON CONFLICT(player_id) DO UPDATE SET risk_level='P0', score=behavior_cases.score+30,
              event_count=behavior_cases.event_count+1, last_seen_at=excluded.last_seen_at,
              status=CASE WHEN behavior_cases.status IN ('resolved','dismissed') THEN 'pending' ELSE behavior_cases.status END`)
            .run(id, now, now);
          behaviorDb.exec('COMMIT');
        } catch (error) {
          try { behaviorDb.exec('ROLLBACK'); } catch {}
          throw error;
        }
        api.logger.info(`admin-bridge behavior flag player=${id}`);
        return { playerId: id, flagged: true, note };
      },
      metrics: async () => {
        const defs = api.staticData.getCurrencyDefs();
        const fields = defs && Array.isArray(defs.currencies)
          ? defs.currencies.filter(row => row && typeof row.dbField === 'string' && row.dbField).map(row => row.dbField)
          : [];
        const users = await db.userRepository.getAllWithCurrency(fields);
        const totals = Object.fromEntries(fields.map(field => [field, 0]));
        for (const user of users) for (const field of fields) totals[field] += Number(user[field]) || 0;
        return { userCount: users.length, onlineCount: api.ws.getOnlineUserIds().length, currencyTotals: totals, source: 'official repositories + official WebSocket' };
      },
      'users-all': async () => {
        const rows = await db.userRepository.getAllWithCurrency(['candles']);
        return { total: rows.length, rows: rows.map(row => publicUser(row)) };
      },
      'users-search': async b => {
        const p = pagination(b);
        const search = string(b.search, '关键词', 120, true).toLowerCase();
        const rows = await db.userRepository.getAllWithCurrency(['candles', 'hearts', 'wax', 'season_candle', 'prestige']);
        const filtered = rows.filter(row => !search || String(row.user_id || '').toLowerCase().includes(search) || String(row.username || '').toLowerCase().includes(search));
        filtered.sort((a, z) => Number(z.last_login || 0) - Number(a.last_login || 0));
        return { total: filtered.length, rows: filtered.slice(p.offset, p.offset + p.limit).map(row => ({ ...publicUser(row), candles: row.candles, hearts: row.hearts, wax: row.wax, season_candle: row.season_candle, prestige: row.prestige })), ...p };
      },
      user: async b => {
        const id = await userExists(uid(b));
        return { user: publicUser(await db.userRepository.getUser(id)), group: await db.userRepository.getUserGroup(id), currency: await db.currencyRepository.getCurrency(id), status: await db.playerStatusRepository.getPlayerStatus(id) };
      },
      username: async b => { const id = await userExists(uid(b)); await db.userRepository.updateUsername(id, string(b.username, '用户名', 100)); return publicUser(await db.userRepository.getUser(id)); },
      online: async () => {
        const ids = api.ws.getOnlineUserIds();
        const users = ids.length ? await db.userRepository.getUsersByIds(ids) : [];
        const rows = await Promise.all(users.map(async row => ({ ...publicUser(row), status: await db.playerStatusRepository.getPlayerStatus(row.user_id) })));
        return { count: ids.length, rows, source: '官方 WebSocket 在线连接，不等同 UDP 房间人数' };
      },
      'currency-read': async b => db.currencyRepository.getCurrency(await userExists(uid(b))),
      currency: async b => {
        const id = await userExists(uid(b)); const field = string(b.field, '货币字段', 64); const op = string(b.operation, '操作', 20);
        const n = integer(b.amount, '数量', 0, 2147483647);
        if (op === 'add') return db.currencyRepository.addCurrency(id, field, n);
        if (op === 'set') return db.currencyRepository.setCurrency(id, field, n);
        if (op === 'deduct') { if (!await db.currencyRepository.deductCurrency(id, field, n)) throw new Error('余额不足，未扣减'); return db.currencyRepository.getCurrency(id); }
        throw new Error('不支持的货币操作');
      },
      inventory: async b => { const id = await userExists(uid(b)); const p = pagination(b); return { unlocks: await db.itemUnlockRepository.getItemUnlocksPaginated(id, p.limit, p.offset), consumables: await db.consumableRepository.getConsumablesPaginated(id, p.limit, p.offset), ...p }; },
      unlock: async b => {
        const id = await userExists(uid(b)); const item = string(b.unlockId, '物品 ID');
        if (b.operation === 'add') await db.itemUnlockRepository.ensureItemUnlock(id, item, string(b.unlockType || 'outfit', '类型', 64), 'admin', 1);
        else if (b.operation === 'delete') await db.itemUnlockRepository.deleteItemUnlock(id, item);
        else throw new Error('无效物品操作');
        return { unlockId: item, result: await db.itemUnlockRepository.getItemUnlock(id, item) };
      },
      'unlock-ack': async b => {
        const unlockId = string(b.unlockId, '解锁 ID', 256);
        const all = b.all === true;
        const ids = all ? (await db.userRepository.getAllWithCurrency(['candles'])).map(row => row.user_id) : [await userExists(uid(b))];
        let acked = 0;
        for (const id of ids) {
          const row = await db.itemUnlockRepository.getItemUnlock(id, unlockId);
          if (row && !row.ack) { await db.itemUnlockRepository.ackItemUnlock(id, unlockId); acked += 1; }
        }
        return { unlockId, scanned: ids.length, acked };
      },
      consumable: async b => {
        const id = await userExists(uid(b)); const item = integer(b.consumableId, '消耗品 ID', 0, 4294967295); const n = integer(b.amount, '数量', 0, 2147483647);
        if (b.operation === 'add') await db.consumableRepository.addConsumable(id, item, n);
        else if (b.operation === 'set') await db.consumableRepository.setConsumable(id, item, n);
        else if (b.operation === 'remove') { const current = await db.consumableRepository.getConsumable(id, item); if (!current || current.quantity < n) throw new Error('消耗品数量不足'); await db.consumableRepository.removeConsumable(id, item, n); }
        else throw new Error('无效消耗品操作');
        return db.consumableRepository.getConsumable(id, item);
      },
      'height-read': async b => {
        const id = await userExists(uid(b));
        const outfit = await db.playerDataRepository.getOutfit(id);
        const raw = outfit && (outfit.outfit_data ?? outfit.outfitData ?? null);
        const data = typeof raw === 'string' ? JSON.parse(raw) : raw;
        if (!data || typeof data !== 'object') throw new Error('玩家没有外观记录，请先让玩家登录生成外观');
        return { height: data.height ?? null, path: 'official' };
      },
      'height-set': async b => {
        const id = await userExists(uid(b));
        const raw = Number(b.height);
        if (!Number.isFinite(raw) || raw < -3 || raw > 3) throw new Error('身高超出允许范围');
        const value = Math.round(raw * 1000) / 1000;
        const outfit = await db.playerDataRepository.getOutfit(id);
        const rawOutfit = outfit && (outfit.outfit_data ?? outfit.outfitData ?? null);
        const data = typeof rawOutfit === 'string' ? JSON.parse(rawOutfit) : rawOutfit;
        if (!data || typeof data !== 'object') throw new Error('玩家没有外观记录，请先让玩家登录生成外观');
        if (b.expectedHash) {
          const raw = typeof rawOutfit === 'string' ? rawOutfit : JSON.stringify(rawOutfit);
          const digest = crypto.createHash('sha256').update(raw).digest('hex');
          if (digest !== b.expectedHash) throw new Error('玩家外观数据已发生变化，请刷新后重试');
        }
        data.height = value;
        await db.playerDataRepository.upsertOutfit(id, JSON.stringify(data));
        return { height: value, path: 'official' };
      },
      'player-data': async b => { const id = await userExists(uid(b)); return { buffs: await db.buffRepository.getActiveBuffsWithGiver(id), userdata: await db.playerDataRepository.getUserdata(id), outfit: await db.playerDataRepository.getOutfit(id), checkpoints: await db.playerDataRepository.getCheckpoints(id) }; },
      buff: async b => {
        const id = await userExists(uid(b)); const item = integer(b.buffId, 'Buff ID', 0, 4294967295); const giver = string(b.giverUserId || id, '来源玩家', 128);
        if (b.operation === 'delete') await db.buffRepository.removePlayerBuff(id, item, giver);
        else if (b.operation === 'add') await db.buffRepository.upsertPlayerBuff(id, item, giver, integer(b.activeUntil, '生效至'), integer(b.cooldownUntil ?? 0, '冷却至'));
        else throw new Error('无效 Buff 操作');
        return db.buffRepository.getActiveBuffsWithGiver(id);
      },
      'outfit-save': async b => { const id = await userExists(uid(b)); await db.playerDataRepository.upsertOutfit(id, JSON.stringify(object(b.outfit, '外观'))); return db.playerDataRepository.getOutfit(id); },
      'collectible-set': async b => {
        const id = await userExists(uid(b)); const collectibleId = string(b.collectibleId, '收集品', 128);
        const level = integer(b.level, '等级', 0, 2147483647); const permanentLevel = integer(b.permanentLevel, '永久等级', 0, 2147483647);
        await db.collectibleRepository.upsertCollectible(id, collectibleId, 0, 0, level, permanentLevel);
        return { collectibleId, level, permanentLevel };
      },
      'progress-operation': async b => {
        const id = await userExists(uid(b)); const kind = string(b.kind, '进度类型', 20); const progressId = string(b.progressId, '进度 ID', 256); const action = string(b.action, '操作', 20); let changed = 0;
        if (kind === 'item') {
          const before = await db.itemUnlockRepository.getItemUnlock(id, progressId);
          if (action === 'unlock') await db.itemUnlockRepository.ensureItemUnlock(id, progressId, string(b.unlockType || 'outfit', '类型', 64), 'admin_panel', 1);
          else if (action === 'remove') await db.itemUnlockRepository.deleteItemUnlock(id, progressId);
          else throw new Error('无效物品进度操作');
          changed = action === 'unlock' ? (before ? 0 : 1) : (before ? 1 : 0);
        } else if (kind === 'world') {
          const before = await db.worldUnlockRepository.getWorldUnlock(id, progressId);
          if (action === 'unlock') await db.worldUnlockRepository.ensureWorldUnlockFull(id, progressId, string(b.unlockType || 'status_service', '类型', 64), 'admin_panel', 1);
          else if (action === 'remove') await db.worldUnlockRepository.deleteWorldUnlock(id, progressId);
          else throw new Error('无效世界进度操作');
          changed = action === 'unlock' ? (before ? 0 : 1) : (before ? 1 : 0);
        } else if (kind === 'collectible') {
          const level = integer(b.level, '等级', 0, 2147483647); const permanentLevel = integer(b.permanentLevel, '永久等级', 0, 2147483647);
          const current = await db.collectibleRepository.getCollectible(id, progressId);
          await db.collectibleRepository.upsertCollectible(id, progressId, current?.used ?? 0, current?.carrying ?? 0, level, permanentLevel);
          changed = !current || Number(current.level || 0) !== level || Number(current.permanent_level || 0) !== permanentLevel ? 1 : 0;
        } else throw new Error('不支持的进度类型');
        return { userId: id, kind, progressId, action, changed, path: 'official' };
      },
      'unlock-batch': async b => {
        const id = await userExists(uid(b)); const items = b.items === undefined ? [] : list(b.items, '物品列表'); const worlds = b.worlds === undefined ? [] : list(b.worlds, '世界列表'); const wings = b.wings === undefined ? [] : list(b.wings, '光翼列表'); const collectibles = b.collectibles === undefined ? [] : list(b.collectibles, '收集品列表');
        let changed = 0;
        for (const item of items) { const name = string(item, '物品 ID', 256); if (!await db.itemUnlockRepository.hasItemUnlock(id, name)) { await db.itemUnlockRepository.ensureItemUnlock(id, name, 'outfit', 'spirit_unlock', 1); changed += 1; } }
        for (const row of worlds) { const item = object(row, '世界项'); const name = string(item.unlockId, '世界 ID', 256); const type = string(item.unlockType || 'status_service', '类型', 64); if (!await db.worldUnlockRepository.hasWorldUnlock(id, name)) { await db.worldUnlockRepository.ensureWorldUnlockFull(id, name, type, 'status_service', 1); changed += 1; } }
        for (const item of wings) { const name = string(item, '光翼名称', 128); if (!await db.wingBuffRepository.getWingBuff(id, name)) { await db.wingBuffRepository.addWingBuff(id, name, Math.floor(Date.now() / 1000)); changed += 1; } }
        for (const row of collectibles) { const item = object(row, '收集品项'); const name = string(item.collectibleId, '收集品', 128); const level = integer(item.level, '等级', 0, 2147483647); const current = await db.collectibleRepository.getCollectible(id, name); if (!current || Number(current.level || 0) < level || Number(current.permanent_level || 0) < level) { await db.collectibleRepository.upsertCollectible(id, name, current?.used ?? 0, current?.carrying ?? 0, Math.max(Number(current?.level || 0), level), Math.max(Number(current?.permanent_level || 0), level)); changed += 1; } }
        return { userId: id, changed, path: 'official' };
      },
      'session-revoke-all': async b => { const id = await userExists(uid(b)); await db.sessionRepository.deleteUserSessions(id); return { userId: id, path: 'official' }; },
      'session-delete': async b => {
        const id = await userExists(uid(b));
        const raw = string(b.token, '会话令牌', 256);
        const hashed = /^[0-9a-f]{64}$/.test(raw) ? raw : crypto.createHash('sha256').update(raw).digest('hex');
        const result = await api.database.prepare('DELETE FROM sessions WHERE user_id=? AND session_token=?').run(id, hashed);
        return { userId: id, removed: Number(result?.changes || 0) };
      },
      'magic-send': async b => {
        const spellId = integer(b.spellId, '魔法 ID', 0, 4294967295); const quantity = integer(b.quantity, '数量', 1, 999); const days = integer(b.days, '有效天数', 1, 365); const subject = string(b.subject, '标题', 120); const body = string(b.body, '正文', 4000); const userIds = list(b.userIds, '收件人').map(value => string(value, '收件人', 128));
        const now = Math.floor(Date.now() / 1000); const expiresAt = now + days * 86400; let delivered = 0;
        for (const userId of userIds) {
          const id = await userExists(userId); const messageId = string(b.messageIds?.[userIds.indexOf(userId)] || b.messageId || crypto.randomUUID(), '消息 ID', 128);
          if (await db.messageRepository.getMessage(messageId, id)) continue;
          await db.messageRepository.adminInsertMessage(messageId, id, 'system', subject, body, 'update', now, expiresAt, '[]', '{}');
          await db.consumableRepository.addConsumable(id, spellId, quantity);
          delivered += 1;
        }
        return { delivered, path: 'official' };
      },
      'social-state': async b => { const id = string(b.socialFeedId, '动态 ID', 160); const state = string(b.state, '状态', 20); if (!['normal', 'deleted'].includes(state)) throw new Error('无效动态状态'); await db.socialFeedRepository.updateFeedState(id, state); return { socialFeedId: id, state, path: 'official' }; },
      'wing-set': async b => {
        const id = await userExists(uid(b)); const count = integer(b.count, '光翼数量', 0, 10000);
        const current = await db.wingBuffRepository.getWingBuffs(id);
        const active = current.filter(row => row.collected && !row.deposited);
        const requested = b.names === undefined ? [] : list(b.names, '光翼名称').map(name => string(name, '光翼名称', 128));
        const known = new Set([...current.map(row => row.name), ...requested]);
        const available = [...known].filter(name => !current.find(row => row.name === name && row.deposited));
        if (count < active.length) {
          for (const row of active.slice(0, active.length - count)) await db.wingBuffRepository.updateWingBuffFields(id, row.name, { collected: 0 });
        } else if (count > active.length) {
          const missing = available.filter(name => !active.some(row => row.name === name)).slice(0, count - active.length);
          for (const name of missing) await db.wingBuffRepository.collectWingBuff(id, name, 1);
        }
        return { count, active: (await db.wingBuffRepository.getWingBuffs(id)).filter(row => row.collected && !row.deposited).length };
      },
      'userdata-save': async b => { const id = await userExists(uid(b)); const time = integer(b.time, '存档时间', 1); const version = integer(b.version, '存档版本'); const current = await db.playerDataRepository.getUserdata(id); if (current && Number(current.time) >= time) throw new Error('时间不比当前存档新，未覆盖'); const result = await db.playerDataRepository.saveUserdataIfNewer(id, time, version, b.data); return { result: result ?? null, userdata: await db.playerDataRepository.getUserdata(id) }; },
      friends: async b => db.friendshipRepository.getFriends(await userExists(uid(b))),
      'friend-operation': async b => {
        const id = await userExists(uid(b)); const friend = await userExists(string(b.friendId, '好友 ID', 128));
        if (id === friend) throw new Error('不能操作自己的好友关系');
        switch (b.operation) {
          case 'add': await db.friendshipRepository.createFriendshipBidirectional(id, friend, string(b.nickname, '备注', 100, true), string(b.friendNickname, '对方备注', 100, true)); break;
          case 'delete': await db.friendshipRepository.softDeleteFriendBidirectional(id, friend); break;
          case 'restore': await db.friendshipRepository.restoreFriendBidirectional(id, friend); break;
          case 'rename': await db.friendshipRepository.setFriendName(id, friend, string(b.nickname, '备注', 100)); break;
          case 'block': await db.friendshipRepository.setFriendBlocked(id, friend, boolean(b.blocked, '拉黑')); break;
          case 'level': await db.friendshipRepository.setRelationshipLevel(id, friend, integer(b.level, '等级', 0, 100)); break;
          case 'abilities': await db.friendshipRepository.setAbilities(id, friend, list(b.abilities, '能力').map(n => integer(n, '能力', 0, 10000))); break;
          default: throw new Error('未知好友操作');
        }
        return db.friendshipRepository.getFriendship(id, friend);
      },
      'chat-messages': async b => {
        const id = await userExists(uid(b)); const end = integer(b.toMs ?? Date.now(), '结束毫秒'); const start = integer(b.fromMs ?? end - 86400000, '起始毫秒', 0, end);
        if (end - start > 31 * 86400000) throw new Error('每次最多查询 31 天');
        const rows = await db.chatRepository.getRecordableMessages(id, start, end);
        const p = pagination(b); return { total: rows.length, rows: rows.slice(p.offset, p.offset + p.limit), ...p, source: '官方 chatRepository：仅有效且可录制的聊天；不是代理抓包记录' };
      },
      reports: async b => { const p = pagination(b); const filters = b.filters === undefined ? {} : object(b.filters, '筛选'); return { player: await db.reportRepository.listPlayerReports(filters, p), social: await db.reportRepository.listSocialFeedReports(filters, p), playerStats: await db.reportRepository.getPlayerReportStats(), socialStats: await db.reportRepository.getSocialFeedReportStats(), ...p }; },
      infractions: async b => { const rows = b.userId ? await db.infractionRepository.getActiveInfractions(await userExists(uid(b))) : await db.infractionRepository.getAllInfractions(); const p = pagination(b); return { total: rows.length, rows: rows.slice(p.offset, p.offset + p.limit), ...p }; },
      'infractions-summary': async b => {
        const now = Math.floor(Date.now() / 1000);
        const all = await db.infractionRepository.getAllInfractions();
        const userId = b.userId ? await userExists(uid(b)) : null;
        const rows = userId ? all.filter(row => String(row.user_id) === userId) : all;
        const isActive = row => row.status === 'active' && (!row.expires_at || Number(row.expires_at) > now);
        const activeBans = rows.filter(row => isActive(row) && row.infraction_type === 'ban');
        const activeWarnings = rows.filter(row => isActive(row) && row.infraction_type !== 'ban');
        const expired = rows.filter(row => row.status === 'active' && row.expires_at && Number(row.expires_at) <= now).length;
        const revoked = rows.filter(row => row.status !== 'active').length;
        const byType = {};
        for (const row of rows) { const type = String(row.infraction_type || 'unknown'); byType[type] = (byType[type] || 0) + 1; }
        const activeBanUsers = new Set(activeBans.map(row => String(row.user_id)));
        const sorted = rows.slice().sort((a, z) => Number(z.created_at || 0) - Number(a.created_at || 0));
        const sortedBans = activeBans.slice().sort((a, z) => Number(a.expires_at || 0) - Number(z.expires_at || 0));
        return { total: rows.length, stats: { total: rows.length, active: activeBans.length + activeWarnings.length, activeBans: activeBans.length, activeWarnings: activeWarnings.length, uniqueBanUsers: activeBanUsers.size, expired, revoked, recent30d: rows.filter(row => Number(row.created_at || 0) >= now - 30 * 86400).length, byType }, active_bans: sortedBans, rows: sorted.slice(0, 500) };
      },
      'infraction-create': async b => { const id = await userExists(uid(b)); await db.infractionRepository.createInfraction(id, string(b.infractionType, '类型', 64), string(b.reason, '原因', 500), Math.floor(Date.now() / 1000), integer(b.expiresAt ?? 0, '到期秒'), b.extra === undefined ? {} : object(b.extra, '附加配置')); return db.infractionRepository.getActiveInfractions(id); },
      'infraction-revoke': async b => { const id = integer(b.id, '违规记录 ID', 1); if (!await db.infractionRepository.getInfractionById(id)) throw new Error('违规记录不存在'); await db.infractionRepository.revokeInfraction(id); return db.infractionRepository.getInfractionById(id); },
      'social-feeds': async b => {
        if (b.feedIds) return db.socialFeedRepository.getFeedsByIds(list(b.feedIds, '动态 ID').map(id => string(id, '动态 ID', 160)));
        const type = string(b.poolType, '池类型', 100); const name = string(b.poolName, '池名称', 128); const limit = pagination(b).limit;
        return b.userId ? db.socialFeedRepository.getUserFeeds(await userExists(uid(b)), type, name, Date.now()) : db.socialFeedRepository.getCuratedFeeds(type, name, Date.now(), limit);
      },
      'social-comments': async b => { const id = string(b.socialFeedId, '动态 ID', 160); await db.socialFeedRepository.updateFeedCommentsEnabled(id, boolean(b.enabled, '评论开关')); return db.socialFeedRepository.getFeedsByIds([id]); },
      quests: async b => { const id = await userExists(uid(b)); const rows = await db.questRepository.getPlayerQuests(id, pagination(b).limit); return rows.map(decorateQuest); },
      'quest-detail': async b => { const id = await userExists(uid(b)); const quest = string(b.questId, '任务实例 ID', 128); const row = await db.questRepository.getQuest(quest, id); if (!row) throw new Error('任务不存在'); return decorateQuest(row); },
      'quest-completions': async b => { const id = await userExists(uid(b)); const names = b.names === undefined ? [] : list(b.names, '任务名').map(value => string(value, '任务名', 128)); return { rows: await db.questRepository.getQuestCompletionSummaries(id, names, string(b.todayDate ?? '', '日期', 16, true)) }; },
      'quest-reset': async b => { const id = await userExists(uid(b)); const quest = string(b.questId, '任务实例 ID', 128); const status = string(b.status, '状态', 32); const current = await db.questRepository.getQuest(quest, id); if (!current) throw new Error('任务不存在'); await db.questRepository.updateQuestStatus(quest, id, status); return decorateQuest(await db.questRepository.getQuest(quest, id)); },
      'quest-collect': async b => { const id = await userExists(uid(b)); const quest = string(b.questId, '任务实例 ID', 128); const current = await db.questRepository.getQuest(quest, id); if (!current) throw new Error('任务不存在'); await db.questRepository.markQuestCollected(quest, id, b.userData === undefined ? {} : object(b.userData, '任务数据')); return decorateQuest(await db.questRepository.getQuest(quest, id)); },
      'quest-expire': async b => { const id = await userExists(uid(b)); await db.questRepository.expireActiveQuests(id, integer(b.nowSec ?? 0, '时间戳')); return { userId: id, expired: true }; },
      'quest-fail-dailies': async b => { const id = await userExists(uid(b)); const lineup = b.lineup === undefined ? [] : list(b.lineup, '阵容').map(value => string(value, '任务名', 128)); await db.questRepository.failDailiesNotInLineup(id, lineup); return { userId: id, lineup: lineup.length }; },
      'player-tasks-reset': async b => {
        const id = await userExists(uid(b));
        const rows = await db.questRepository.getPlayerQuests(id, 200);
        const active = rows.filter(row => row.status === 'active');
        for (const row of active) await db.questRepository.updateQuestStatus(row.quest_id, id, 'failed');
        return { userId: id, reset: active.length, total: rows.length };
      },
      'player-tasks-expire': async b => {
        const id = await userExists(uid(b));
        const before = await db.questRepository.getPlayerQuests(id, 200);
        await db.questRepository.expireActiveQuests(id, integer(b.nowSec ?? 0, '时间戳'));
        const after = await db.questRepository.getPlayerQuests(id, 200);
        const expired = before.filter(row => row.status === 'active').length - after.filter(row => row.status === 'active').length;
        return { userId: id, expired: Math.max(0, expired) };
      },
      'quest-update': async b => {
        const id = await userExists(uid(b)); const quest = string(b.questId, '任务 ID', 128); const current = await db.questRepository.getQuest(quest, id); if (!current) throw new Error('任务不存在');
        if (b.progress !== undefined) await db.questRepository.updateQuestProgressFull(quest, id, integer(b.progress, '进度'), string(b.status, '状态', 64), object(b.userData ?? {}, '任务数据'));
        else await db.questRepository.updateQuestState(quest, id, string(b.status, '状态', 64), object(b.userData ?? {}, '任务数据'));
        return decorateQuest(await db.questRepository.getQuest(quest, id));
      },
      daily: async () => ({ config: await api.dailyQuest.getConfig(), schedule: await api.dailyQuest.getSchedule(), dates: await api.dailyQuest.getBeijingDateStrings() }),
      'daily-schedule': async () => {
        const schedule = await api.dailyQuest.getSchedule();
        const dates = await api.dailyQuest.getBeijingDateStrings();
        const raw = (schedule && schedule.quest_schedule) || [];
        const defs = api.staticData.getQuestDefs();
        const rows = Array.isArray(defs) ? defs : (defs && defs.get_quest_defs) || [];
        const infoById = {};
        for (const def of rows) {
          if (!def || !def.id) continue;
          const stats = Array.isArray(def.completion_stats_types) ? def.completion_stats_types : [];
          const values = Array.isArray(def.completion_stats_values) ? def.completion_stats_values : [];
          infoById[def.id] = { category: def.category || '', landmark: def.landmark || '', completion: stats.map((s, i) => `${s}=${values[i] ?? '?'}`).join(', ') };
        }
        return { todayStr: dates && dates.todayStr, tomorrowStr: dates && dates.tomorrowStr, rows: raw.map(item => ({ quest_id: item.quest_id, ...(infoById[item.quest_id] || {}), epoch: item.epoch })) };
      },
      'daily-stats': async () => {
        const schedule = await api.dailyQuest.getSchedule();
        const raw = (schedule && schedule.quest_schedule) || [];
        const names = [...new Set(raw.map(item => String(item.quest_id)))];
        if (!names.length) return { rows: [] };
        const placeholders = names.map(() => '?').join(',');
        const grouped = await api.database.prepare(`SELECT quest_name, status, COUNT(*) AS c FROM quests WHERE quest_name IN (${placeholders}) GROUP BY quest_name, status`).all(...names);
        const byName = {};
        for (const row of grouped) {
          const name = String(row.quest_name);
          byName[name] = byName[name] || {};
          byName[name][String(row.status)] = Number(row.c);
        }
        return { rows: names.map(name => ({ quest_id: name, active: byName[name]?.active || 0, completed: byName[name]?.completed || 0, claimed: byName[name]?.claimed || 0, failed: byName[name]?.failed || 0 })) };
      },
      'daily-config': async b => { await api.dailyQuest.setConfig(object(b.config, '每日配置')); return api.dailyQuest.getConfig(); },
      'daily-refresh': async () => { await api.dailyQuest.refreshDailyQuestConfig(); await api.dailyQuest.materializeLineup(); return api.dailyQuest.getSchedule(); },
      event: async () => ({ meta: await api.eventEngine.meta(), schedule: await api.eventEngine.getSchedule(Date.now()), doc: await api.eventEngine.readDoc() }),
      'event-schedule-at': async b => { const at = integer(b.at ?? Date.now(), '毫秒时间戳'); return { serverTime: at, schedule: await api.eventEngine.getSchedule(at) }; },
      'event-preview-schedule': async b => {
        const at = integer(b.at ?? Date.now(), '毫秒时间戳');
        const schedule = await api.eventEngine.getSchedule(at);
        const source = (schedule && schedule.event_schedule) || {};
        const baseTime = Number(source.base_time || 0);
        const events = Array.isArray(source.events) ? source.events : [];
        const normalizeStart = value => {
          const raw = Number(value);
          if (!Number.isFinite(raw)) return null;
          if (raw >= 100000000000) return Math.trunc(raw);
          if (raw >= 1000000000) return Math.trunc(raw * 1000);
          return Math.trunc((baseTime + raw) * 1000);
        };
        return {
          at,
          validUntil: Number(source.valid_until || 0),
          events: events.map(event => {
            const starts = (Array.isArray(event.when) ? event.when : []).map(normalizeStart).filter(value => value !== null);
            const duration = Number(event.duration || 0);
            const active = starts.some(start => start <= at && (duration >= 99999999 || at < start + duration * 60000));
            const upcoming = !active && starts.some(start => start > at);
            return { name: String(event.name || ''), duration, starts, status: active ? 'active' : (upcoming ? 'upcoming' : 'ended') };
          }),
        };
      },
      'event-preview': async b => ({ validation: await api.eventEngine.validateDoc(object(b.doc, '活动文档')), preview: await api.eventEngine.previewDoc(b.doc, integer(b.at ?? Date.now(), '预览毫秒')) }),
      'event-write': async b => { throw new Error('多文件事件配置不支持整份保存，请直接编辑各 events/*.yml 文件后 reload'); },
      'event-reload': async () => { await api.eventEngine.reload(); return api.eventEngine.meta(); },
      'season-progress': async b => { const id = await userExists(uid(b)); const seasonId = string(b.seasonId, '季节 ID', 64); await db.seasonRepository.completeSeasonProgress(id, seasonId); return { userId: id, seasonId, completed: true }; },
      'static-read': async b => { const filename = string(b.filename, '文件', 128); if (!files.has(filename)) throw new Error('文件不在白名单'); return { filename, data: await api.staticData.loadDataFile(filename) }; },
      'static-write': async b => {
        const filename = string(b.filename, '文件', 128); if (!files.has(filename)) throw new Error('文件不在白名单'); if (b.data === undefined || b.data === null || typeof b.data !== 'object') throw new Error('文件数据必须为 JSON 对象或数组');
        if (filename === 'wax_yield.json') integer(b.data.multiplier, '倍率', 1, 100);
        const previous = await api.staticData.loadDataFile(filename);
        const fingerprint = crypto.createHash('sha256').update(JSON.stringify(previous)).digest('hex');
        if (b.revision !== fingerprint) throw new Error('数据已改变，请重新读取后保存');
        const backupDir = path.join(path.dirname(secretFile), '.admin-backups'); fs.mkdirSync(backupDir, { recursive: true, mode: 0o700 });
        fs.writeFileSync(path.join(backupDir, `${Date.now()}-${crypto.randomUUID()}-${filename}`), JSON.stringify(previous), { mode: 0o600, flag: 'wx' });
        await api.staticData.writeDataFile(filename, b.data); return { filename, saved: true };
      },
      messages: async b => { const id = await userExists(uid(b)); const p = pagination(b); return { rows: await db.messageRepository.getAllMessages(id, p.limit, p.offset), unread: await db.messageRepository.getUnreadMessageCount(id), ...p }; },
      'messages-status': async b => ({ rows: await db.messageRepository.getMessagesWithStatus(await userExists(uid(b)), undefined, pagination(b).limit) }),
      'message-send': async b => { const id = await userExists(string(b.toUserId, '收件玩家', 128)); const request = string(b.requestId, '请求 ID', 128); return { messageId: request, delivered: await sendMessage(b, id, request) }; },
      'message-broadcast': async b => {
        const request = string(b.requestId, '请求 ID', 128); string(b.subject, '标题', 120); string(b.body, '正文', 4000);
        const users = await db.userRepository.getAllWithCurrency(['candles']); let delivered = 0; let skipped = 0;
        for (const user of users) {
          const messageId = crypto.createHash('sha256').update(`${request}:${user.user_id}`).digest('hex').slice(0, 32);
          const uuid = `${messageId.slice(0, 8)}-${messageId.slice(8, 12)}-${messageId.slice(12, 16)}-${messageId.slice(16, 20)}-${messageId.slice(20)}`;
          if (await sendMessage(b, user.user_id, uuid)) delivered++; else skipped++;
        }
        return { total: users.length, delivered, skipped, requestId: request };
      },
      'message-update': async b => { const id = string(b.messageId, '消息 ID', 128); await db.messageRepository.adminUpdateMessage(id, string(b.subject, '标题', 120), string(b.body, '正文', 4000), 'update', integer(b.expiresAt, '过期秒'), JSON.stringify(b.attachments ?? []), JSON.stringify(b.properties ?? {})); return { messageId: id, saved: true }; },
      'message-delete': async b => { const id = string(b.messageId, '消息 ID', 128); await db.messageRepository.adminDeleteGlobalMessageStatus(id); await db.messageRepository.adminDeleteMessage(id); return { messageId: id, deleted: true }; },
      'grant-currency-users': async b => {
        const memory = availableMemoryMb();
        if (memory !== null && memory < 150) throw new Error(`可用内存仅 ${memory}MB，已停止批量发放`);
        const userIds = list(b.userIds, '玩家列表').slice(0, 50).map(id => string(id, '玩家 ID', 64));
        const fields = list(b.fields, '货币字段').slice(0, 100).map(field => string(field, '货币字段', 64));
        const amount = integer(b.amount, '数量', 1, 1000000);
        let operations = 0; const failures = [];
        for (const userId of userIds) for (const field of fields) {
          try { await db.currencyRepository.addCurrency(userId, field, amount); operations += 1; }
          catch (error) { if (failures.length < 20) failures.push(`${userId.slice(0, 8)}/${field}:${error.message}`); }
        }
        return { users: userIds.length, fields: fields.length, amount, operations, failures, mode: 'add' };
      },
      'grant-spells-users': async b => {
        const memory = availableMemoryMb();
        if (memory !== null && memory < 150) throw new Error(`可用内存仅 ${memory}MB，已停止批量发放`);
        const userIds = list(b.userIds, '玩家列表').slice(0, 50).map(id => string(id, '玩家 ID', 64));
        const ids = list(b.spellIds, '魔法 ID').slice(0, 200).map(id => integer(id, '魔法 ID', 0, 4294967295));
        const amount = integer(b.amount, '数量', 1, 1000);
        let operations = 0; const failures = [];
        for (const userId of userIds) for (const spellId of ids) {
          try { await db.consumableRepository.addConsumable(userId, spellId, amount); operations += 1; }
          catch (error) { if (failures.length < 20) failures.push(`${userId.slice(0, 8)}/${spellId}:${error.message}`); }
        }
        return { users: userIds.length, spells: ids.length, amount, operations, failures, mode: 'add' };
      },
      'catalog-currency': async () => {
        const defs = api.staticData.getCurrencyDefs();
        const rows = defs && Array.isArray(defs.currencies) ? defs.currencies : [];
        return rows.filter(row => row && typeof row.dbField === 'string' && row.dbField).map(row => ({ field: row.dbField, name: row.name || row.dbField }));
      },
      'catalog-spells': async () => {
        const defs = api.staticData.getConsumableDefs();
        const rows = Array.isArray(defs) ? defs : (defs && defs.get_consumable_defs) || [];
        return rows.filter(row => row && row.category === 'spell' && Number.isSafeInteger(row.id)).map(row => ({ id: row.id, name: row.name || String(row.id) }));
      },
      'currency-zero-all': async () => {
        const memory = availableMemoryMb();
        if (memory !== null && memory < 150) throw new Error(`可用内存仅 ${memory}MB，已停止货币归零`);
        const fields = (await handlers['catalog-currency']()).map(row => row.field);
        const users = await db.userRepository.getAllWithCurrency(['candles']);
        let operations = 0; const failures = [];
        for (const user of users) {
          const current = await db.currencyRepository.getCurrency(user.user_id);
          for (const field of fields) {
            const value = Number(current && current[field]);
            if (!Number.isSafeInteger(value) || value <= 0) continue;
            try {
              const removed = await db.currencyRepository.deductCurrency(user.user_id, field, value);
              if (removed === false) throw new Error('deduct returned false');
              operations += 1;
            } catch (error) {
              if (failures.length < 20) failures.push(`${user.user_id.slice(0, 8)}/${field}:${error.message}`);
            }
          }
        }
        return { users: users.length, fields: fields.length, operations, failures, complete: failures.length === 0, mode: 'zero' };
      },
      'grant-currency-all': async b => {
        const memory = availableMemoryMb();
        if (memory !== null && memory < 180) throw new Error(`可用内存仅 ${memory}MB，已停止批量发放`);
        const currency = await handlers['catalog-currency']();
        const fields = Array.isArray(b.fields) && b.fields.length ? b.fields.map(field => string(field, '货币字段', 64)) : currency.map(row => row.field);
        const amount = integer(b.amount, '数量', 1, 1000000);
        const users = await db.userRepository.getAllWithCurrency(['candles']);
        const { offset, end } = batchWindow(b, users.length);
        let operations = 0; const failures = [];
        for (const user of users.slice(offset, end)) for (const field of fields) {
          try { await db.currencyRepository.addCurrency(user.user_id, field, amount); operations += 1; }
          catch (error) { if (failures.length < 20) failures.push(`${field}:${error.message}`); }
        }
        return { totalUsers: users.length, offset, processed: end - offset, nextOffset: end, done: end >= users.length, fields: fields.length, amount, operations, failures, mode: 'add' };
      },
      'grant-spells-all': async b => {
        const memory = availableMemoryMb();
        if (memory !== null && memory < 180) throw new Error(`可用内存仅 ${memory}MB，已停止批量发放`);
        const spells = await handlers['catalog-spells']();
        const ids = Array.isArray(b.spellIds) && b.spellIds.length ? b.spellIds.map(id => integer(id, '魔法 ID', 0, 4294967295)) : spells.map(row => row.id);
        const amount = integer(b.amount, '数量', 1, 1000);
        const users = await db.userRepository.getAllWithCurrency(['candles']);
        const { offset, end } = batchWindow(b, users.length);
        let operations = 0; const failures = [];
        for (const user of users.slice(offset, end)) for (const spellId of ids) {
          try { await db.consumableRepository.addConsumable(user.user_id, spellId, amount); operations += 1; }
          catch (error) { if (failures.length < 20) failures.push(`${spellId}:${error.message}`); }
        }
        return { totalUsers: users.length, offset, processed: end - offset, nextOffset: end, done: end >= users.length, spells: ids.length, amount, operations, failures, mode: 'add' };
      },
      'ws-send': async b => { const id = await userExists(uid(b)); const sent = api.ws.sendToUser(id, object(b.message, '通知')); if (!sent) throw new Error('玩家不在线或发送失败'); return { delivered: true, userId: id }; },
      'ws-broadcast': async b => { const ids = api.ws.getOnlineUserIds(); if (!ids.length) throw new Error('没有在线玩家，未发送'); const sent = api.ws.broadcast(object(b.message, '通知'), string(b.excludeUserId, '排除玩家', 128, true) || undefined); return { delivered: sent, online: ids.length }; },
      'system-broadcast': async b => {
        const text = string(b.message ?? b.msg ?? b.text, '广播内容', 2000);
        if (!await db.userRepository.getUser(SYSTEM_BROADCAST_USER_ID)) throw new Error('系统公告账号不存在，请先停机创建');
        const ids = api.ws.getOnlineUserIds();
        if (!ids.length) throw new Error('没有在线玩家，未发送');
        const sent = api.ws.sendChat(SYSTEM_BROADCAST_USER_ID, { msg: text, lvl: 'Unknown', ch: 'general', recordable: false });
        if (!sent) throw new Error('广播未送达');
        return { delivered: sent, online: ids.length, senderId: SYSTEM_BROADCAST_USER_ID };
      },
      'system-send': async b => {
        const text = string(b.message ?? b.msg ?? b.text, '通知内容', 2000);
        const targetId = await userExists(string(b.userId, '玩家 ID', 128));
        if (!await db.userRepository.getUser(SYSTEM_BROADCAST_USER_ID)) throw new Error('系统公告账号不存在，请先停机创建');
        const sent = api.ws.sendChat(SYSTEM_BROADCAST_USER_ID, { msg: text, lvl: 'Unknown', ch: 'general', toUserId: targetId, recordable: false });
        if (!sent) throw new Error('玩家不在线或发送失败');
        return { delivered: true, userId: targetId, senderId: SYSTEM_BROADCAST_USER_ID };
      },
    };
    api.route('POST /plugin/admin-bridge/:action', async (req, res) => {
      if (!authorize(req)) return res.status(401).json({ ok: false, error: 'unauthorized' });
      const action = req.params.action;
      if (!Object.hasOwn(handlers, action)) return res.status(404).json({ ok: false, error: 'unknown_action' });
      try {
        const b = object(req.body, '请求体');
        const data = await handlers[action](b);
        api.logger.info(`admin action=${action} actor=${String(req.headers['x-admin-actor'] || 'admin').replace(/[^\w.@-]/g, '').slice(0, 64)} result=ok`);
        if (writes.has(action)) api.logger.info(`audit action=${action} target=${String(b.userId || b.toUserId || b.socialFeedId || b.filename || '').replace(/[^\w.-]/g, '').slice(0,128)}`);
        const response = { ok: true, data: data ?? null };
        if (action === 'static-read') response.data.revision = crypto.createHash('sha256').update(JSON.stringify(response.data.data)).digest('hex');
        return res.json(response);
      } catch (error) {
        api.logger.warn(`admin action=${action} failed=${error.message}`);
        return res.status(400).json({ ok: false, error: error.message || 'operation_failed' });
      }
    });
    api.logger.info('SkyLine admin-bridge v2.0.0 enabled; official APIs only');
  },
};
