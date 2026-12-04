'use strict';

module.exports = {
  name: 'motd-manager',
  version: '1.0.0',
  init(api) {
    api.route('POST /account/get_motd', (req, res) => {
      const motd = api.staticData.getMotd();
      if (!motd || typeof motd !== 'object' || Array.isArray(motd)) {
        return res.status(503).json({ error: 'motd_unavailable' });
      }
      return res.json(motd);
    });
    api.logger.info('motd-manager enabled');
  },
  dispose() {},
};
