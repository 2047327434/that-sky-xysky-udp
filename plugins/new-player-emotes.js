'use strict';

const fs = require('fs');
const path = require('path');

const DB_PATH = '/opt/xysky/data/db/sky.db';
const BACKUP_DIR = '/opt/xysky/data/server/emote-repair-backups';
const COLLECTIBLE_FILE = '/opt/xysky/data/clients/CollectibleDefs.json';
const MAX_OUTPUT_BYTES = 256 * 1024;

let maxLevels = new Map();
let grantDb = null;

function fnv1a(value) {
  let hash = 2166136261;
  for (const byte of Buffer.from(String(value), 'utf8')) {
    hash ^= byte;
    hash = Math.imul(hash, 16777619) >>> 0;
  }
  return hash >>> 0;
}

function loadMaxLevels(api) {
  try {
    const parsed = JSON.parse(fs.readFileSync(COLLECTIBLE_FILE, 'utf8'));
    const rows = Array.isArray(parsed) ? parsed : [];
    maxLevels = new Map();
    for (const row of rows) {
      if (!row || typeof row.name !== 'string' || !Number.isInteger(row.max_level)) continue;
      maxLevels.set(fnv1a(row.name), row.max_level);
    }
  } catch (error) {
    maxLevels = new Map();
    api.logger.warn('new-player-emotes collectible defs load failed: ' + error.message);
  }
}

function openGrantDb(api) {
  try {
    const { DatabaseSync } = require('node:sqlite');
    grantDb = new DatabaseSync(DB_PATH);
    grantDb.exec('PRAGMA query_only=ON');
  } catch (error) {
    grantDb = null;
    api.logger.warn('new-player-emotes grant db open failed: ' + error.message);
  }
}

function isBundleGranted(userId) {
  if (!grantDb) return false;
  try {
    return Boolean(grantDb.prepare('SELECT 1 FROM new_player_bundle_grants WHERE user_id = ?').get(userId));
  } catch (error) {
    return false;
  }
}

function backupUserdata(userId, encoded) {
  fs.mkdirSync(BACKUP_DIR, { recursive: true, mode: 0o700 });
  const file = path.join(BACKUP_DIR, `${userId}-${Date.now()}.b64`);
  fs.writeFileSync(file, encoded, { mode: 0o600 });
}

function updateEmoteLevels(encoded) {
  const raw = Buffer.from(encoded, 'base64');
  if (raw.length > MAX_OUTPUT_BYTES) throw new Error('userdata 过大');
  const text = raw.toString('utf8');
  const nul = (text.match(/\0+$/) || [''])[0];
  const body = text.slice(0, text.length - nul.length);
  const data = JSON.parse(body);
  const groups = data && data.menu && data.menu.emote_groups;
  if (!Array.isArray(groups)) return { changed: false, encoded };
  let changed = false;
  for (const group of groups) {
    if (!group || !Array.isArray(group.emotes)) continue;
    for (const emote of group.emotes) {
      if (!emote || Number(emote.type) !== 1) continue;
      const max = maxLevels.get(Number(emote.id) >>> 0);
      if (!max || Number(emote.level) >= max) continue;
      emote.level = max;
      changed = true;
    }
  }
  if (!changed) return { changed: false, encoded };
  return { changed: true, encoded: Buffer.from(JSON.stringify(data) + nul, 'utf8').toString('base64') };
}

async function repairUser(api, userId) {
  if (!isBundleGranted(userId)) return { skipped: 'not_bundle_user' };
  const row = await api.db.playerDataRepository.getUserdata(userId);
  if (!row || typeof row.data !== 'string' || !row.data) return { skipped: 'no_userdata' };
  const result = updateEmoteLevels(row.data);
  if (!result.changed) return { changed: 0 };
  backupUserdata(userId, row.data);
  const now = Math.floor(Date.now() / 1000);
  const time = Math.max(now, Number(row.time || 0) + 1);
  await api.db.playerDataRepository.saveUserdataIfNewer(userId, time, row.version, result.encoded);
  api.logger.info(`new-player-emotes repaired user=${userId}`);
  return { changed: 1 };
}

function scheduleRepair(api, userId, delays) {
  for (const delay of delays) {
    setTimeout(() => {
      repairUser(api, userId).catch(error => {
        api.logger.warn(`new-player-emotes retry failed user=${userId} error=${error.message}`);
      });
    }, delay);
  }
}

module.exports = {
  name: 'new-player-emotes',
  version: '1.0.2',
  init(api) {
    loadMaxLevels(api);
    openGrantDb(api);
    api.on('onPlayerConnect', async event => {
      scheduleRepair(api, event.getUuid(), [0, 2000, 6000]);
    });
    api.on('onPlayerDisconnect', async event => {
      scheduleRepair(api, event.getUuid(), [0, 1000, 3000, 8000]);
    });
    api.logger.info(`new-player-emotes enabled: ${maxLevels.size} collectible defs`);
  },
  dispose() {
    if (grantDb) { try { grantDb.close(); } catch {} grantDb = null; }
  },
  _updateEmoteLevels: updateEmoteLevels
};
