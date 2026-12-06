'use strict';

const fs = require('node:fs');
const path = require('node:path');
let DatabaseSync = null;
try { ({ DatabaseSync } = require('node:sqlite')); } catch {}

const DEFAULT_DB = process.env.BEHAVIOR_DB || '/opt/xysky-admin/state/behavior_watch.db';
const RULES_FILE = process.env.BEHAVIOR_RULES_FILE || '/opt/xysky/data/server/behavior_rules.json';
const RETENTION_SECONDS = 7 * 86400;

const DEFAULT_RULES = {
  chatBurst: { window: 60, count: 20, weight: 5, severity: 'P2', category: 'chat_spam' },
  chatRepeat: { window: 60, count: 5, weight: 15, severity: 'P1', category: 'chat_repeat' },
  socialBurst: { window: 600, count: 6, weight: 15, severity: 'P1', category: 'social_harass' },
  messageBurst: { window: 600, count: 20, weight: 15, severity: 'P1', category: 'message_bomb' },
  connectChurn: { window: 600, count: 8, weight: 3, severity: 'P2', category: 'connect_churn', queue: false },
  observeRoutes: ['POST /account/set_friends', 'POST /account/set_friend_statues', 'POST /account/send_message'],
  thresholds: { P0: 50, P1: 25, P2: 12 },
};

function loadRules() {
  try {
    const raw = JSON.parse(fs.readFileSync(RULES_FILE, 'utf8'));
    return {
      ...DEFAULT_RULES,
      ...raw,
      thresholds: { ...DEFAULT_RULES.thresholds, ...(raw.thresholds || {}) },
    };
  } catch (error) {
    return DEFAULT_RULES;
  }
}

function riskLevel(score, thresholds) {
  if (score >= thresholds.P0) return 'P0';
  if (score >= thresholds.P1) return 'P1';
  if (score >= thresholds.P2) return 'P2';
  return 'none';
}

function playerFromBody(body) {
  const candidates = [body.user_id, body.userId, body.user, body.player_id, body.playerId];
  for (const value of candidates) {
    if (typeof value === 'string' && value.trim()) return value.trim().slice(0, 128);
  }
  return '';
}

module.exports = {
  name: 'behavior-watch',
  version: '1.0.0',

  init(api) {
    let db = null;
    if (DatabaseSync) {
      try {
        fs.mkdirSync(path.dirname(DEFAULT_DB), { recursive: true, mode: 0o700 });
        db = new DatabaseSync(DEFAULT_DB);
        db.exec('PRAGMA journal_mode=DELETE');
        db.exec('PRAGMA busy_timeout=3000');
        db.exec(`CREATE TABLE IF NOT EXISTS behavior_events (
          event_id INTEGER PRIMARY KEY AUTOINCREMENT,
          player_id TEXT NOT NULL,
          category TEXT NOT NULL,
          severity TEXT NOT NULL,
          weight INTEGER NOT NULL,
          detail TEXT NOT NULL DEFAULT '',
          occurred_at INTEGER NOT NULL
        )`);
        db.exec('CREATE INDEX IF NOT EXISTS idx_behavior_events_player ON behavior_events(player_id, occurred_at DESC)');
        db.exec('CREATE INDEX IF NOT EXISTS idx_behavior_events_time ON behavior_events(occurred_at DESC)');
        db.exec(`CREATE TABLE IF NOT EXISTS behavior_cases (
          case_id INTEGER PRIMARY KEY AUTOINCREMENT,
          player_id TEXT NOT NULL UNIQUE,
          status TEXT NOT NULL DEFAULT 'pending',
          risk_level TEXT NOT NULL DEFAULT 'P2',
          score INTEGER NOT NULL DEFAULT 0,
          event_count INTEGER NOT NULL DEFAULT 0,
          first_seen_at INTEGER NOT NULL,
          last_seen_at INTEGER NOT NULL,
          claimed_by TEXT,
          claimed_at INTEGER,
          claim_expires_at INTEGER,
          resolved_by TEXT,
          resolved_at INTEGER,
          resolution TEXT,
          note TEXT
        )`);
        db.exec('CREATE INDEX IF NOT EXISTS idx_behavior_cases_state ON behavior_cases(status, last_seen_at DESC)');
        fs.chmodSync(DEFAULT_DB, 0o600);
        api.logger.info(`behavior-watch enabled file=${DEFAULT_DB}`);
      } catch (error) {
        db = null;
        api.logger.warn('behavior-watch unavailable: ' + error.message);
      }
    } else {
      api.logger.warn('behavior-watch unavailable: node:sqlite is not supported');
    }

    if (!db) return;

    const rules = loadRules();
    const windows = new Map();
    const insertEvent = db.prepare('INSERT INTO behavior_events(player_id,category,severity,weight,detail,occurred_at) VALUES (?,?,?,?,?,?)');
    const upsertCase = db.prepare(`INSERT INTO behavior_cases(player_id,status,risk_level,score,event_count,first_seen_at,last_seen_at)
      VALUES (?, 'pending', ?, ?, 1, ?, ?)
      ON CONFLICT(player_id) DO UPDATE SET
        risk_level=excluded.risk_level,
        score=behavior_cases.score+excluded.score,
        event_count=behavior_cases.event_count+1,
        last_seen_at=MAX(behavior_cases.last_seen_at, excluded.last_seen_at),
        status=CASE WHEN behavior_cases.status IN ('resolved','dismissed') THEN 'pending' ELSE behavior_cases.status END,
        claimed_by=CASE WHEN behavior_cases.status IN ('resolved','dismissed') THEN NULL ELSE behavior_cases.claimed_by END,
        claimed_at=CASE WHEN behavior_cases.status IN ('resolved','dismissed') THEN NULL ELSE behavior_cases.claimed_at END,
        claim_expires_at=CASE WHEN behavior_cases.status IN ('resolved','dismissed') THEN NULL ELSE behavior_cases.claim_expires_at END`);
    const pruneEvents = db.prepare('DELETE FROM behavior_events WHERE occurred_at<?');
    const pruneCases = db.prepare('DELETE FROM behavior_cases WHERE last_seen_at<?');

    function prune(now) {
      try {
        pruneEvents.run(now - RETENTION_SECONDS);
        pruneCases.run(now - RETENTION_SECONDS);
      } catch (error) {
        api.logger.warn('behavior-watch prune failed: ' + error.message);
      }
    }

    function windowFor(key) {
      let entry = windows.get(key);
      if (!entry) {
        entry = { times: [], texts: new Map() };
        windows.set(key, entry);
      }
      return entry;
    }

    function trim(times, window, now) {
      const cutoff = now - window;
      while (times.length && times[0] < cutoff) times.shift();
    }

    function record(playerId, category, severity, weight, detail, now, queue) {
      try {
        insertEvent.run(playerId, category, severity, weight, String(detail || '').slice(0, 300), now);
        if (queue === false) return;
        const totals = db.prepare('SELECT COALESCE(SUM(weight),0) AS score FROM behavior_events WHERE player_id=? AND occurred_at>=?')
          .get(playerId, now - RETENTION_SECONDS);
        const level = riskLevel(Number(totals.score) || 0, rules.thresholds);
        if (level === 'none') return;
        upsertCase.run(playerId, level, weight, now, now);
        api.logger.info(`behavior-watch hit player=${playerId} category=${category} severity=${severity} level=${level}`);
      } catch (error) {
        api.logger.warn('behavior-watch write failed: ' + error.message);
      }
    }

    api.on('onPlayerChat', async event => {
      const playerId = String(event.userId || '').slice(0, 128);
      const text = String(event.getMessage() || '').trim();
      if (!playerId || !text) return;
      const now = Math.floor(Date.now() / 1000);
      const entry = windowFor('chat:' + playerId);
      entry.times.push(now);
      trim(entry.times, Math.max(rules.chatBurst.window, rules.chatRepeat.window), now);
      if (entry.times.length >= rules.chatBurst.count) {
        record(playerId, rules.chatBurst.category, rules.chatBurst.severity, rules.chatBurst.weight,
          `${rules.chatBurst.window} 秒内 ${entry.times.length} 条消息`, now, true);
        entry.times.length = 0;
      }
      const key = text.slice(0, 120);
      const stamps = entry.texts.get(key) || [];
      stamps.push(now);
      trim(stamps, rules.chatRepeat.window, now);
      entry.texts.set(key, stamps);
      if (stamps.length >= rules.chatRepeat.count) {
        record(playerId, rules.chatRepeat.category, rules.chatRepeat.severity, rules.chatRepeat.weight,
          `重复内容 ${stamps.length} 次：${key.slice(0, 40)}`, now, true);
        entry.texts.delete(key);
      }
    }, { priority: 2 });

    api.on('onPlayerConnect', async event => {
      const playerId = String(event.getUuid() || '').slice(0, 128);
      if (!playerId) return;
      const now = Math.floor(Date.now() / 1000);
      const entry = windowFor('conn:' + playerId);
      entry.times.push(now);
      trim(entry.times, rules.connectChurn.window, now);
      if (entry.times.length >= rules.connectChurn.count) {
        record(playerId, rules.connectChurn.category, rules.connectChurn.severity, rules.connectChurn.weight,
          `${rules.connectChurn.window} 秒内 ${entry.times.length} 次连接`, now, rules.connectChurn.queue !== false);
        entry.times.length = 0;
      }
    });

    for (const route of rules.observeRoutes || []) {
      const category = route.includes('set_friend') ? rules.socialBurst.category : rules.messageBurst.category;
      const rule = route.includes('set_friend') ? rules.socialBurst : rules.messageBurst;
      api.route(route, async (req, res, next) => {
        try {
          const playerId = playerFromBody(req.body || {});
          if (playerId) {
            const now = Math.floor(Date.now() / 1000);
            const entry = windowFor(route + ':' + playerId);
            entry.times.push(now);
            trim(entry.times, rule.window, now);
            if (entry.times.length >= rule.count) {
              record(playerId, category, rule.severity, rule.weight,
                `${rule.window} 秒内 ${entry.times.length} 次 ${route.split(' ').pop()}`, now, true);
              entry.times.length = 0;
            }
          }
        } catch (error) {
          api.logger.warn('behavior-watch observe failed: ' + error.message);
        }
        return next ? next() : undefined;
      });
    }

    prune(Math.floor(Date.now() / 1000));
    const timer = setInterval(() => prune(Math.floor(Date.now() / 1000)), 6 * 3600 * 1000);
    timer.unref?.();
  },
};
