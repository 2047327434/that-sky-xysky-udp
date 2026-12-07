'use strict';

const fs = require('fs');

const SHOP_NUMBERS = [0, 1000, 2000];
const MARKER_FILE = '/opt/xysky/data/server/emote-max-backfill.json';
const SOURCE = 'emote_max';

let catalog = new Map(); // emote name -> { levels: string[] }
let allItemIds = [];

function buildCatalog(api) {
  const next = new Map();
  for (const num of SHOP_NUMBERS) {
    let shop = null;
    try {
      shop = api.staticData.getSpiritShops(num);
    } catch (error) {
      api.logger.warn(`emote-max shop ${num} load failed: ${error.message}`);
    }
    if (!shop) continue;
    const stack = [shop];
    while (stack.length) {
      const node = stack.pop();
      if (!node || typeof node !== 'object') continue;
      if (Array.isArray(node)) {
        for (const child of node) stack.push(child);
        continue;
      }
      if (typeof node.nm === 'string' && node.typ === 'spirit_upgrade') {
        const match = /^emote_upgrade_([a-z0-9_]+)_(\d{2})$/.exec(node.nm);
        if (match) {
          const entry = next.get(match[1]) || { levels: [] };
          if (!entry.levels.includes(node.nm)) entry.levels.push(node.nm);
          next.set(match[1], entry);
        }
      }
      for (const value of Object.values(node)) {
        if (value && typeof value === 'object') stack.push(value);
      }
    }
  }
  catalog = next;
  allItemIds = [];
  for (const entry of catalog.values()) allItemIds.push(...entry.levels);
}

async function applyToUser(api, userId) {
  if (!catalog.size) return { world: 0, items: 0 };
  const itemIds = new Set(await api.db.itemUnlockRepository.getItemUnlockIds(userId));
  const worldIds = new Set(await api.db.worldUnlockRepository.getWorldUnlockIds(userId));
  let world = 0;
  let items = 0;
  for (const [name, entry] of catalog) {
    if (!worldIds.has(name)) {
      await api.db.worldUnlockRepository.ensureWorldUnlockFull(userId, name, 'emote', SOURCE, 1);
      world += 1;
    }
    for (const unlockId of entry.levels) {
      if (itemIds.has(unlockId)) continue;
      await api.db.itemUnlockRepository.ensureItemUnlock(userId, unlockId, 'spirit_upgrade', SOURCE, 1);
      items += 1;
    }
  }
  return { world, items };
}

function applyLater(api, userId, delays) {
  for (const delay of delays) {
    setTimeout(() => {
      applyToUser(api, userId)
        .then(result => {
          if (result.world || result.items) {
            api.logger.info(`emote-max applied user=${userId} world=${result.world} items=${result.items}`);
          }
        })
        .catch(error => api.logger.warn(`emote-max failed user=${userId} error=${error.message}`));
    }, delay);
  }
}

async function backfillAll(api) {
  let users = [];
  try {
    users = await api.db.userRepository.getAllWithCurrency(['candles']);
  } catch (error) {
    api.logger.warn(`emote-max backfill user list failed: ${error.message}`);
    return;
  }
  let usersChanged = 0;
  let worldAdded = 0;
  let itemsAdded = 0;
  for (let index = 0; index < users.length; index += 1) {
    const userId = users[index].user_id;
    try {
      const result = await applyToUser(api, userId);
      if (result.world || result.items) usersChanged += 1;
      worldAdded += result.world;
      itemsAdded += result.items;
    } catch (error) {
      api.logger.warn(`emote-max backfill failed user=${userId} error=${error.message}`);
    }
    if ((index + 1) % 25 === 0) {
      api.logger.info(`emote-max backfill progress ${index + 1}/${users.length} users=${usersChanged} world=${worldAdded} items=${itemsAdded}`);
      await new Promise(resolve => setTimeout(resolve, 200));
    }
  }
  fs.mkdirSync(require('path').dirname(MARKER_FILE), { recursive: true });
  fs.writeFileSync(MARKER_FILE, JSON.stringify({ doneAt: Math.floor(Date.now() / 1000), users: users.length, usersChanged, worldAdded, itemsAdded }), { mode: 0o600 });
  api.logger.info(`emote-max backfill done users=${users.length} changed=${usersChanged} world=${worldAdded} items=${itemsAdded}`);
}

module.exports = {
  name: 'new-player-emotes',
  version: '2.0.0',
  init(api) {
    buildCatalog(api);
    if (!catalog.size) {
      api.logger.warn('emote-max catalog empty, plugin disabled');
      return;
    }
    api.logger.info(`emote-max enabled emotes=${catalog.size} unlocks=${allItemIds.length}`);
    api.on('onPlayerConnect', async event => {
      applyLater(api, event.getUuid(), [500, 3000, 8000]);
    });
    if (!fs.existsSync(MARKER_FILE)) {
      setTimeout(() => {
        backfillAll(api).catch(error => api.logger.warn(`emote-max backfill failed: ${error.message}`));
      }, 20000);
    }
  },
  dispose() {}
};
