'use strict';

const fs = require('fs');
const configPath = '/opt/xysky/data/server/wax_yield.json';
let active;

function readMultiplier(api) {
  try {
    const config = JSON.parse(fs.readFileSync(configPath, 'utf8'));
    if (Number.isInteger(config.multiplier) && config.multiplier >= 1 && config.multiplier <= 100) return config.multiplier;
  } catch (error) {
    if (error.code === 'ENOENT') return 5;
    api.logger.error('wax-yield config read failed: ' + error.message);
  }
  return 1;
}

module.exports = {
  name: 'wax-yield',
  version: '4.0.0',
  init(api) {
    if (active) return;
    const repository = api.db.currencyRepository;
    const original = repository.updateCurrencyMulti;
    const state = { repository, original };
    state.update = function (userId, amounts, ...args) {
      if (!amounts || !Number.isFinite(amounts.wax) || amounts.wax <= 0) return original.call(this, userId, amounts, ...args);
      const stack = new Error().stack || '';
      if (!stack.includes('._applyRewards (')) return original.call(this, userId, amounts, ...args);
      const multiplier = readMultiplier(api);
      if (multiplier === 1) return original.call(this, userId, amounts, ...args);
      const scaled = { ...amounts, wax: amounts.wax * multiplier };
      api.logger.info(`wax-yield ordinary pickup wax=${amounts.wax} multiplier=${multiplier} awarded=${scaled.wax}`);
      return original.call(this, userId, scaled, ...args);
    };
    repository.updateCurrencyMulti = state.update;
    active = state;
    api.logger.info('wax-yield v4 enabled; ordinary wax rewards use ' + configPath);
  },
  dispose() {
    if (!active) return;
    if (active.repository.updateCurrencyMulti === active.update) active.repository.updateCurrencyMulti = active.original;
    active = undefined;
  },
};
