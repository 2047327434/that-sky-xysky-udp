const crypto = require('node:crypto');

const HUAWEI_CLIENT_ID = '105091411';
const HUAWEI_ISSUER = 'https://accounts.huawei.com';
const JWKS_URL = 'https://oauth-login.cloud.huawei.com/oauth2/v3/certs';
const JWKS_TTL_MS = 3600 * 1000;
const STEAM_ID = /^\d{17}$/;

function fail(res, message, status = 200) {
  return res.status(status).json({ error: message });
}

function base64urlToBuffer(value) {
  return Buffer.from(String(value).replace(/-/g, '+').replace(/_/g, '/'), 'base64');
}

function decodeJson(segment) {
  return JSON.parse(base64urlToBuffer(segment).toString('utf8'));
}

function linksFromBinds(binds) {
  return (binds || []).filter(Boolean).map(bind => ({
    type: bind.type,
    player_id: bind.external_id,
    external_id: bind.external_id,
    external_account_type: bind.type,
    alias: bind.alias || '',
  }));
}

module.exports = {
  name: 'account-link', version: '1.1.0',
  init(api) {
    let keys = new Map();
    let fetchedAt = 0;

    async function loadKeys(force = false) {
      if (!force && keys.size && Date.now() - fetchedAt < JWKS_TTL_MS) return keys;
      const response = await fetch(JWKS_URL, { signal: AbortSignal.timeout(5000) });
      if (!response.ok) throw new Error(`JWKS ${response.status}`);
      const body = await response.json();
      const next = new Map();
      for (const jwk of body.keys || []) {
        if (!jwk.kid || jwk.kty !== 'RSA') continue;
        next.set(jwk.kid, crypto.createPublicKey({ key: jwk, format: 'jwk' }));
      }
      if (!next.size) throw new Error('JWKS 为空');
      keys = next;
      fetchedAt = Date.now();
      return keys;
    }

    async function verifyHuaweiToken(token) {
      const parts = String(token || '').split('.');
      if (parts.length !== 3) throw new Error('签名格式无效');
      const header = decodeJson(parts[0]);
      const claims = decodeJson(parts[1]);
      if (header.alg !== 'RS256' || !header.kid) throw new Error('签名算法无效');
      let key = (await loadKeys()).get(header.kid);
      if (!key) key = (await loadKeys(true)).get(header.kid);
      if (!key) throw new Error('找不到签名公钥');
      const ok = crypto.verify('RSA-SHA256', Buffer.from(`${parts[0]}.${parts[1]}`), key, base64urlToBuffer(parts[2]));
      if (!ok) throw new Error('签名校验失败');
      if (claims.iss !== HUAWEI_ISSUER) throw new Error('签发方不匹配');
      const audiences = Array.isArray(claims.aud) ? claims.aud : [claims.aud];
      if (!audiences.includes(HUAWEI_CLIENT_ID)) throw new Error('客户端 ID 不匹配');
      if (!claims.sub) throw new Error('缺少账号标识');
      if (typeof claims.exp === 'number' && claims.exp * 1000 < Date.now()) throw new Error('凭据已过期');
      return claims;
    }

    async function sessionUser(req, body) {
      const token = String(req.headers['x-session-token'] || body.session || '');
      if (!token) throw new Error('缺少会话');
      let session = await api.db.sessionRepository.getSessionByToken(token);
      if (!session) {
        const hashed = crypto.createHash('sha256').update(token).digest('hex');
        session = await api.db.sessionRepository.getSessionByToken(hashed);
      }
      if (!session) throw new Error('会话无效');
      if (session.expires_at && Number(session.expires_at) * 1000 < Date.now()) throw new Error('会话已过期');
      const userId = String(session.user_id || '');
      if (!userId) throw new Error('会话缺少用户');
      if (body.user_id && String(body.user_id) !== userId) throw new Error('会话与用户不匹配');
      return userId;
    }

    async function bindHuawei(res, userId, body) {
      const claims = await verifyHuaweiToken(body.signature);
      if (String(body.player_id || claims.sub) !== claims.sub) return fail(res, '账号标识不一致');

      const externalId = String(claims.sub);
      const alias = String(claims.nickname || claims.display_name || body.alias || '').slice(0, 64);
      const allBinds = await api.db.userBindRepository.getAllUserBinds();
      for (const row of allBinds) {
        if (String(row.user_id) === userId) continue;
        const binds = typeof row.binds === 'string' ? JSON.parse(row.binds || '[]') : (row.binds || []);
        if (binds.some(bind => bind && bind.type === 'Huawei' && String(bind.external_id) === externalId)) {
          return fail(res, '该华为账号已绑定其他玩家');
        }
      }

      const current = await api.db.userBindRepository.getUserBinds(userId);
      const others = current.filter(bind => bind && bind.type !== 'Huawei');
      const existing = current.find(bind => bind && bind.type === 'Huawei');
      if (existing && String(existing.external_id) !== externalId) return fail(res, '当前账号已绑定其他华为账号');
      const binds = [...others, { type: 'Huawei', external_id: externalId, alias, bound_at: Math.floor(Date.now() / 1000) }];
      await api.db.userBindRepository.saveUserBinds(userId, binds);
      api.logger.info(`account-link bound Huawei user=${userId}`);
      return res.json({ result: 'ok', binds });
    }

    // Steam: the client sends a TGC-issued JWT (sub = SteamID64, sub_type = Steam).
    // There is no public key for that issuer, so only the token structure and its
    // self-consistency with player_id are checked here. Keep this in mind when
    // exposing the server outside a trusted community.
    function decodeSteamToken(token) {
      const parts = String(token || '').split('.');
      if (parts.length !== 3) return null;
      try {
        const header = decodeJson(parts[0]);
        const claims = decodeJson(parts[1]);
        if (header.alg !== 'ES256' || claims.sub_type !== 'Steam' || !STEAM_ID.test(String(claims.sub))) return null;
        if (typeof claims.exp === 'number' && claims.exp * 1000 < Date.now()) return null;
        return claims;
      } catch (error) {
        return null;
      }
    }

    async function bindSteam(res, userId, body) {
      const playerId = String(body.player_id || body.id2 || '').trim();
      const token = String(body.signature || body.signature2 || '').trim();
      const alias = String(body.alias || '').slice(0, 64);
      const claims = STEAM_ID.test(playerId) ? decodeSteamToken(token) : null;
      const current = await api.db.userBindRepository.getUserBinds(userId);
      const currentLinks = linksFromBinds(current);
      if (!claims || String(claims.sub) !== playerId) {
        api.logger.warn(`account-link steam rejected user=${userId} reason=invalid_token`);
        return res.json({ result: 'rejected', external_links: currentLinks });
      }

      const allBinds = await api.db.userBindRepository.getAllUserBinds();
      for (const row of allBinds) {
        if (String(row.user_id) === userId) continue;
        const binds = typeof row.binds === 'string' ? JSON.parse(row.binds || '[]') : (row.binds || []);
        if (binds.some(bind => bind && bind.type === 'Steam' && String(bind.external_id) === playerId)) {
          api.logger.warn(`account-link steam mismatch user=${userId} reason=bound_elsewhere`);
          return res.json({ result: 'mismatch', external_links: currentLinks });
        }
      }

      const others = current.filter(bind => bind && bind.type !== 'Steam');
      const existing = current.find(bind => bind && bind.type === 'Steam');
      if (existing && String(existing.external_id) !== playerId) {
        return res.json({ result: 'mismatch', external_links: currentLinks });
      }
      if (existing) {
        return res.json({ result: 'already', external_links: currentLinks });
      }
      const binds = [...others, { type: 'Steam', external_id: playerId, alias, bound_at: Math.floor(Date.now() / 1000) }];
      await api.db.userBindRepository.saveUserBinds(userId, binds);
      api.logger.info(`account-link bound Steam user=${userId} steam=${playerId}`);
      return res.json({ result: 'ok', external_links: linksFromBinds(binds) });
    }

    api.route('POST /account/link_external', async (req, res, next) => {
      try {
        const body = req.body || {};
        const type = String(body.external_account_type || '').trim();
        if (type !== 'Huawei' && type !== 'Steam') return next();
        const userId = await sessionUser(req, body);
        if (type === 'Huawei') return await bindHuawei(res, userId, body);
        return await bindSteam(res, userId, body);
      } catch (error) {
        api.logger.warn(`account-link link failed: ${error.message}`);
        return fail(res, error.message || '绑定失败');
      }
    });

    api.logger.info('account-link enabled: Huawei + Steam bind via official userBindRepository');
  },
};
