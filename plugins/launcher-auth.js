const crypto = require('node:crypto');

const RESOURCE_LIST = [
  'device_capabilities', 'userdata', 'set_friends', 'set_friend_statues', 'online_friends',
  'set_rank', 'currency', 'forge_rates', 'motd', 'outfit_defs', 'achievements',
  'achievement_stats', 'relationship_defs', 'questionnaires', 'event_schedule',
  'set_world_quests', 'iap_list', 'invite_list', 'unlocks', 'get_shop', 'spirit_shops',
  'collectibles', 'wing_buffs', 'gift_messages', 'set_app_badge_number',
  'get_consumable_defs', 'get_consumables', 'get_buff_defs', 'get_buffs', 'get_lootboxes',
  'checkpoints', 'generic_shop_defs', 'external_account_friends', 'serendipity_matches',
  'get_star_tag_defs', 'status_unlocks', 'free_gifts', 'get_map_defs', 'achievement_defs',
  'achievement_stats_tracking', 'event_currency_defs', 'infractions', 'get_user_profile',
  'emote_sequences', 'video_defs', 'radiance_spawn_defs', 'messages',
];

// 客户端账号枚举里没有自定义类型，Twitch 在本服不可用，用它承载启动器令牌。
const LAUNCHER_TYPES = new Set(['Twitch', 'Launcher']);

module.exports = {
  name: 'launcher-auth', version: '1.0.0',
  init(api) {
    const db = api.db;

    async function findSession(token) {
      let row = await db.sessionRepository.getSessionByToken(token);
      if (!row) {
        const hashed = crypto.createHash('sha256').update(token).digest('hex');
        row = await db.sessionRepository.getSessionByToken(hashed);
      }
      return row;
    }

    api.route('POST /account/auth/login', async (req, res, next) => {
      const body = req.body || {};
      const type = String(body.type || '');
      if (!LAUNCHER_TYPES.has(type)) return next();
      const token = String(body.key || body.signature || body.session || req.headers['x-session-token'] || '');
      const tokenSource = body.key ? 'key' : (body.signature ? 'signature' : (body.session ? 'session' : (req.headers['x-session-token'] ? 'header' : 'none')));
      if (!token) {
        api.logger.warn(`launcher-auth rejected type=${type}: missing token source=${tokenSource}`);
        return res.json({ result: 'not_found' });
      }

      let session = null;
      try {
        session = await findSession(token);
      } catch (error) {
        api.logger.warn('launcher-auth session lookup failed: ' + error.message);
        return next();
      }
      if (!session) {
        const digest = crypto.createHash('sha256').update(token).digest('hex').slice(0, 12);
        api.logger.warn(`launcher-auth rejected type=${type} source=${tokenSource} token_sha=${digest} body_keys=${Object.keys(body).sort().join(',')}`);
        return res.json({ result: 'not_found' });
      }
      const userId = String(session.user_id || '');
      if (!userId) return next();
      if (session.expires_at && Number(session.expires_at) * 1000 < Date.now()) return next();

      const [authInfo, user] = await Promise.all([
        db.authRepository.getAuthInfo(userId),
        db.userRepository.getUser(userId),
      ]);
      try {
        await db.userRepository.updateLastLogin(userId);
      } catch (error) {
        api.logger.warn('launcher-auth update last login failed: ' + error.message);
      }
      api.logger.info(`launcher-auth login user=${userId} type=${type}`);

      return res.json({
        authinfo: {
          user: userId,
          device: (authInfo && authInfo.device_id) || session.device_id || '',
          key: (authInfo && authInfo.auth_key) || '',
          recovery_token: (authInfo && authInfo.recovery_token) || '',
        },
        session: token,
        resource_list: RESOURCE_LIST,
        external_links: [],
        player_badge_type: Number((user && user.player_badge_type) ?? -1),
      });
    });

    api.logger.info('launcher-auth enabled: Twitch/Launcher login accepts launcher session tokens');
  },
};
