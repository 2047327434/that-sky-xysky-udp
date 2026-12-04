'use strict';

const fs = require('fs');
const { DatabaseSync } = require('node:sqlite');

const DB_PATH = '/opt/xysky/data/db/sky.db';
const BACKUP_DIR = '/opt/xysky/backups';
const TARGET_LEVEL = 12;

module.exports = {
  name: 'collectible-level-12',
  version: '1.0.0',
  init(api) {
    let rows = [];
    try {
      const database = new DatabaseSync(DB_PATH);
      try {
        database.exec('PRAGMA query_only=ON');
        rows = database.prepare(
          'SELECT user_id, collectible_id, used, carrying, level, permanent_level ' +
          'FROM collectibles WHERE level = 6 AND permanent_level = 12'
        ).all();
      } finally { database.close(); }
    } catch (error) {
      api.logger.warn('collectible-level-12 read failed: ' + error.message);
      return;
    }
    if (!rows.length) {
      api.logger.info('collectible-level-12 no rows to update');
      return;
    }
    try {
      fs.mkdirSync(BACKUP_DIR, { recursive: true });
      fs.writeFileSync(
        `${BACKUP_DIR}/collectible-level12-${Date.now()}.json`,
        JSON.stringify(rows, null, 2),
        { mode: 0o600 }
      );
    } catch (error) {
      api.logger.warn('collectible-level-12 backup failed: ' + error.message);
      return;
    }
    (async () => {
      let updated = 0;
      const failures = [];
      for (const row of rows) {
        try {
          await api.db.collectibleRepository.upsertCollectible(
            row.user_id, row.collectible_id, row.used, row.carrying, TARGET_LEVEL, TARGET_LEVEL
          );
          updated++;
        } catch (error) {
          failures.push(`${row.user_id}/${row.collectible_id}: ${error.message}`);
        }
      }
      api.logger.info(`collectible-level-12 updated=${updated} failed=${failures.length}`);
      for (const failure of failures.slice(0, 10)) api.logger.warn('collectible-level-12 ' + failure);
    })();
  },
  dispose() {}
};
