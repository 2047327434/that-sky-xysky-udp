'use strict';

// 一次性迁移已完成；该插件不再直接打开主库，仅保留占位避免重复登记。
module.exports = {
  name: 'collectible-level-12',
  version: '1.0.0',
  init(api) {
    api.logger.info('collectible-level-12 migration already applied; plugin is a no-op');
  },
  dispose() {},
};
