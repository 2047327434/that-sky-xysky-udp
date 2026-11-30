'use strict';

const http = require('node:http');
const net = require('node:net');
const fs = require('node:fs');
const { spawn, spawnSync } = require('node:child_process');

const upstreamHost = process.env.UPSTREAM_HOST || '127.0.0.1';
const upstreamPort = Number(process.env.UPSTREAM_PORT || 18080);
const listenHost = process.env.LISTEN_HOST || '127.0.0.1';
const listenPort = Number(process.env.LISTEN_PORT || 18081);
const legacyListenPort = Number(process.env.LEGACY_LISTEN_PORT || 25565);
const motdOverrideOnly = process.env.MOTD_OVERRIDE_ONLY === '1';
const motdPath = '/account/get_motd';
const friendJoinPath = '/account/join_friend_game';
const onlineFriendsPath = '/account/get_online_friends';
const onlineFriendsScript = process.env.ONLINE_FRIENDS_SCRIPT || '/opt/xysky/motd-proxy/online-friends.py';
const chatArchiveScript = process.env.CHAT_ARCHIVE_SCRIPT || '/opt/xysky/motd-proxy/archive-chat.py';
const motdFile = process.env.MOTD_FILE || '/var/lib/xysky-motd/motd.json';
const downloadPath = '/downloads/example-client.zip';
const downloadFile = process.env.DOWNLOAD_FILE || '/opt/xysky/motd-proxy/downloads/example-client.zip';
const wsFixDownloadPath = '/downloads/example-client-ws-fix.apk';
const wsFixDownloadFile = process.env.WS_FIX_DOWNLOAD_FILE || '/opt/xysky/motd-proxy/downloads/example-client-ws-fix.apk';
const defaultMotd = 'Welcome to your Sky private server.';
const chatDebug = process.env.CHAT_DEBUG === '1';
const chatPaths = new Set(['/account/chat/send', '/account/get_pending_messages', '/account/join_friend_game', '/account/get_online_friends', '/account/get_friend_statues', '/account/get_relationship_abilities', '/service/relationship/api/v1/free_gifts/get_pending', '/service/relationship/api/v1/get_all_friend_gist']);

function describeChatValue(value, depth = 0, field = '') {
  if (Array.isArray(value)) {
    return { type: 'array', length: value.length, sample: value.length && depth < 3 ? describeChatValue(value[0], depth + 1) : undefined };
  }
  if (value && typeof value === 'object') {
    return { type: 'object', keys: Object.keys(value).sort(), fields: depth < 3
      ? Object.fromEntries(Object.entries(value).map(([key, item]) => [key, describeChatValue(item, depth + 1, key)])) : undefined };
  }
  return { type: typeof value, value: ['recvd', 'type', 'to_currency_type', 'to_currency_count', 'currency_count', 'status'].includes(field) ? value : undefined, length: typeof value === 'string' ? value.length : undefined };
}

function describeChatJson(body) {
  try {
    return describeChatValue(JSON.parse(body.toString('utf8')));
  } catch {
    return { invalidJson: true, bytes: body.length };
  }
}

function archiveChatMessage(requestBody, responseBody, statusCode, headers) {
  if (statusCode !== 200) return;
  try {
    const request = JSON.parse(requestBody.toString('utf8'));
    const response = JSON.parse(responseBody.toString('utf8'));
    const sessionIds = [headers['x-session-id'], headers['x-session-token'], headers.session, request.session]
      .filter(value => typeof value === 'string' && value && value.length <= 256);
    if (!request || typeof request !== 'object' || Array.isArray(request)
      || !response || typeof response !== 'object' || Array.isArray(response)
      || typeof request.user !== 'string' || !request.user || request.user.length > 128
      || typeof request.msg !== 'string' || !request.msg.trim()
      || request.msg.length > 4096 || typeof response.msg_id !== 'string'
      || !response.msg_id || response.msg_id.length > 128) return;
    const child = spawn('python3', [chatArchiveScript], { stdio: ['pipe', 'ignore', 'pipe'] });
    const errorChunks = [];
    child.stderr.on('data', chunk => { if (errorChunks.length < 4) errorChunks.push(chunk); });
    child.on('error', () => console.error('chat archive process could not start'));
    child.on('close', code => {
      if (code !== 0) console.error(`chat archive failed code=${code} ${Buffer.concat(errorChunks).toString('utf8').trim().slice(0, 160)}`);
    });
    child.stdin.on('error', () => {});
    child.stdin.end(JSON.stringify({
      message_id: response.msg_id,
      session_ids: sessionIds,
      sender_id: typeof request.user_id === 'string' ? request.user_id : null,
      recipient_id: request.user,
      channel: typeof request.ch === 'string' ? request.ch : null,
      level_id: typeof request.lvl === 'string' ? request.lvl : null,
      message: request.msg,
    }));
  } catch {}
}

function describeJsonShape(value, depth = 0) {
  if (Array.isArray(value)) return { type: 'array', length: value.length, sample: value.length && depth < 3 ? describeJsonShape(value[0], depth + 1) : undefined };
  if (value && typeof value === 'object') return { type: 'object', keys: Object.keys(value).sort(), fields: depth < 3 ? Object.fromEntries(Object.entries(value).map(([key, item]) => [key, describeJsonShape(item, depth + 1)])) : undefined };
  return { type: value === null ? 'null' : typeof value };
}

function normalizeMessageRedeem(body) {
  let data;
  try { data = JSON.parse(body.toString('utf8')); } catch { return { body, converted: false, keys: [] }; }
  if (!data || typeof data !== 'object' || Array.isArray(data)) return { body, converted: false, keys: [] };
  const keys = Object.keys(data).sort();
  if (Array.isArray(data.message_ids) && data.message_ids.length) return { body, converted: false, keys };
  let ids = [];
  let source = '';
  if (typeof data.message_id === 'string' && data.message_id) {
    ids = [data.message_id]; source = 'message_id';
  } else if (typeof data.messageId === 'string' && data.messageId) {
    ids = [data.messageId]; source = 'messageId';
  } else if (typeof data.id === 'string' && data.id) {
    ids = [data.id]; source = 'id';
  } else if (data.message && typeof data.message === 'object') {
    const id = data.message.message_id || data.message.messageId || data.message.id;
    if (typeof id === 'string' && id) { ids = [id]; source = 'message'; }
  } else if (Array.isArray(data.messages)) {
    ids = data.messages.map(item => typeof item === 'string' ? item : item?.message_id || item?.messageId || item?.id)
      .filter(id => typeof id === 'string' && id);
    if (ids.length) source = 'messages';
  }
  if (!ids.length) return { body, converted: false, keys };
  data.message_ids = ids;
  return { body: Buffer.from(JSON.stringify(data)), converted: true, keys, source, count: ids.length };
}

function currentMotd() {
  try {
    const value = JSON.parse(fs.readFileSync(motdFile, 'utf8')).motd;
    if (typeof value === 'string' && Array.from(value).length <= 512) return value;
  } catch (error) {
    if (error.code !== 'ENOENT') console.error(`Unable to read MOTD configuration: ${error.code || error.name}`);
  }
  return defaultMotd;
}

function replaceMotd(body) {
  const data = JSON.parse(body.toString('utf8'));
  if (data && typeof data === 'object' && Object.hasOwn(data, 'motd')) {
    data.motd = currentMotd();
  }
  return Buffer.from(JSON.stringify(data));
}

function replaceOnlineFriends(requestBody, responseBody) {
  const original = JSON.parse(responseBody.toString('utf8'));
  if (!original || typeof original !== 'object' || !Array.isArray(original.online_friends)) return responseBody;
  const result = spawnSync('/usr/bin/python3', [onlineFriendsScript], {
    input: requestBody,
    encoding: 'utf8',
    timeout: 1500,
    maxBuffer: 64 * 1024,
    env: process.env,
  });
  if (result.status !== 0 || result.error) {
    console.error(`online friends lookup failed: ${result.error?.code || result.status}`);
    return responseBody;
  }
  const value = JSON.parse(result.stdout);
  if (!Array.isArray(value.online_friends)) return responseBody;
  original.online_friends = value.online_friends;
  console.info(`online friends override count=${value.online_friends.length}`);
  return Buffer.from(JSON.stringify(original));
}

function serveDownload(req, res, file = downloadFile, filename = 'sky-client-0.35.1-423272-installed-splits.zip') {
  if (req.method !== 'GET' && req.method !== 'HEAD') {
    res.writeHead(405, { allow: 'GET, HEAD', 'cache-control': 'no-store' });
    res.end();
    return;
  }
  let stat;
  try {
    stat = fs.statSync(file);
  } catch {
    res.writeHead(404, { 'cache-control': 'no-store' });
    res.end();
    return;
  }
  if (!stat.isFile()) {
    res.writeHead(404, { 'cache-control': 'no-store' });
    res.end();
    return;
  }
  const headers = {
    'accept-ranges': 'bytes',
    'cache-control': 'public, max-age=3600',
    'content-type': 'application/vnd.android.package-archive',
    'content-disposition': `attachment; filename="${filename}"`,
  };
  let start = 0;
  let end = stat.size - 1;
  if (req.headers.range) {
    const match = /^bytes=(\d*)-(\d*)$/.exec(req.headers.range);
    if (!match || (!match[1] && !match[2])) {
      res.writeHead(416, { ...headers, 'content-range': `bytes */${stat.size}` });
      res.end();
      return;
    }
    if (!match[1]) {
      const suffix = Number(match[2]);
      if (!Number.isSafeInteger(suffix) || suffix < 1) {
        res.writeHead(416, { ...headers, 'content-range': `bytes */${stat.size}` });
        res.end();
        return;
      }
      start = Math.max(0, stat.size - suffix);
    } else {
      start = Number(match[1]);
      if (match[2]) end = Number(match[2]);
    }
    if (!Number.isSafeInteger(start) || !Number.isSafeInteger(end) || start > end || start >= stat.size) {
      res.writeHead(416, { ...headers, 'content-range': `bytes */${stat.size}` });
      res.end();
      return;
    }
    end = Math.min(end, stat.size - 1);
    headers['content-range'] = `bytes ${start}-${end}/${stat.size}`;
    headers['content-length'] = String(end - start + 1);
    res.writeHead(206, headers);
  } else {
    headers['content-length'] = String(stat.size);
    res.writeHead(200, headers);
  }
  if (req.method === 'HEAD') {
    res.end();
    return;
  }
  const stream = fs.createReadStream(file, { start, end });
  stream.on('error', () => res.destroy());
  stream.pipe(res);
}

function handleRequest(req, res) {
  const requestPath = req.url.split('?', 1)[0];
  if (requestPath === downloadPath) {
    serveDownload(req, res);
    return;
  }
  if (requestPath === wsFixDownloadPath) {
    serveDownload(req, res, wsFixDownloadFile, 'sky-client-0.35.1-423272-ws-host-fix-base.apk');
    return;
  }
  if (req.method === 'POST' && requestPath === '/service/message/api/v1/redeem') {
    const chunks = [];
    req.on('data', chunk => chunks.push(chunk));
    req.on('end', () => {
      const original = Buffer.concat(chunks);
      const normalized = req.headers['content-encoding']
        ? { body: original, converted: false, keys: [] }
        : normalizeMessageRedeem(original);
      if (normalized.converted) {
        console.info(`message redeem normalized source=${normalized.source} id_count=${normalized.count}`);
      } else {
        console.info(`message redeem passthrough keys=${normalized.keys.join(',') || 'invalid_json'}`);
      }
      const headers = { ...req.headers, host: `${upstreamHost}:${upstreamPort}`, 'content-length': String(normalized.body.length) };
      delete headers['transfer-encoding'];
      const upstream = http.request({ host: upstreamHost, port: upstreamPort, method: req.method, path: req.url, headers }, upstreamRes => {
        const responseChunks = [];
        upstreamRes.on('data', chunk => responseChunks.push(chunk));
        upstreamRes.on('end', () => {
          const responseBody = Buffer.concat(responseChunks);
          let shape;
          try { shape = describeJsonShape(JSON.parse(responseBody.toString('utf8'))); } catch { shape = { invalidJson: true, bytes: responseBody.length }; }
          console.info(`message redeem response status=${upstreamRes.statusCode} ${JSON.stringify(shape)}`);
          res.writeHead(upstreamRes.statusCode, upstreamRes.statusMessage, upstreamRes.headers);
          res.end(responseBody);
        });
      });
      upstream.on('error', () => {
        if (!res.headersSent) res.writeHead(502, { 'content-type': 'text/plain; charset=utf-8' });
        res.end('Upstream unavailable');
      });
      upstream.end(normalized.body);
    });
    req.on('error', () => res.destroy());
    return;
  }
  const rewrite = motdOverrideOnly || (req.method === 'POST' && requestPath === motdPath);
  const inspectFriendJoin = req.method === 'POST' && requestPath === friendJoinPath;
  const inspectOnlineFriends = req.method === 'POST' && requestPath === onlineFriendsPath;
  const diagnoseChat = chatDebug && req.method === 'POST' && chatPaths.has(requestPath);
  const archiveChat = req.method === 'POST' && requestPath === '/account/chat/send';
  const headers = { ...req.headers, host: `${upstreamHost}:${upstreamPort}` };
  if (rewrite || inspectFriendJoin || inspectOnlineFriends || diagnoseChat || archiveChat) delete headers['accept-encoding'];
  let requestBody = Buffer.alloc(0);
  if (inspectOnlineFriends || diagnoseChat || archiveChat) {
    const chunks = [];
    let requestBytes = 0;
    let requestBodyTooLarge = false;
    req.on('data', chunk => {
      requestBytes += chunk.length;
      if (archiveChat && requestBytes > 16384) {
        requestBodyTooLarge = true;
        chunks.length = 0;
      } else if (!requestBodyTooLarge) chunks.push(chunk);
    });
    req.on('end', () => {
      if (!requestBodyTooLarge) requestBody = Buffer.concat(chunks);
      if (diagnoseChat) console.error(`chat request ${requestPath} headers=${Object.keys(req.headers).sort().join(',')} ${JSON.stringify(describeChatJson(requestBody))}`);
    });
  }

  const upstream = http.request({
    host: upstreamHost,
    port: upstreamPort,
    method: req.method,
    path: req.url,
    headers,
  }, upstreamRes => {
    if (inspectOnlineFriends && upstreamRes.statusCode === 200) {
      const chunks = [];
      upstreamRes.on('data', chunk => chunks.push(chunk));
      upstreamRes.on('end', () => {
        let body = Buffer.concat(chunks);
        try { body = replaceOnlineFriends(requestBody, body); } catch (error) { console.error(`online friends response failed: ${error.name}`); }
        const responseHeaders = { ...upstreamRes.headers, 'content-type': 'application/json; charset=utf-8', 'content-length': String(body.length), 'cache-control': 'no-store' };
        for (const name of ['content-encoding', 'transfer-encoding', 'etag', 'content-md5']) delete responseHeaders[name];
        res.writeHead(upstreamRes.statusCode, upstreamRes.statusMessage, responseHeaders);
        res.end(body);
      });
      return;
    }
    if (archiveChat) {
      const chunks = [];
      upstreamRes.on('data', chunk => chunks.push(chunk));
      upstreamRes.on('end', () => {
        const body = Buffer.concat(chunks);
        archiveChatMessage(requestBody, body, upstreamRes.statusCode, req.headers);
        if (diagnoseChat) console.error(`chat response ${requestPath} status=${upstreamRes.statusCode} ${JSON.stringify(describeChatJson(body))}`);
        res.writeHead(upstreamRes.statusCode, upstreamRes.statusMessage, upstreamRes.headers);
        res.end(body);
      });
      return;
    }
    if (diagnoseChat) {
      const chunks = [];
      upstreamRes.on('data', chunk => chunks.push(chunk));
      upstreamRes.on('end', () => {
        const body = Buffer.concat(chunks);
        console.error(`chat response ${requestPath} status=${upstreamRes.statusCode} ${JSON.stringify(describeChatJson(body))}`);
        res.writeHead(upstreamRes.statusCode, upstreamRes.statusMessage, upstreamRes.headers);
        res.end(body);
      });
      return;
    }
    if ((!rewrite && !inspectFriendJoin) || upstreamRes.statusCode !== 200) {
      res.writeHead(upstreamRes.statusCode, upstreamRes.statusMessage, upstreamRes.headers);
      upstreamRes.pipe(res);
      return;
    }

    const chunks = [];
    upstreamRes.on('data', chunk => chunks.push(chunk));
    upstreamRes.on('end', () => {
      let body;
      try {
        const source = Buffer.concat(chunks);
        if (inspectFriendJoin) {
          body = source;
        } else body = replaceMotd(source);
      } catch {
        res.writeHead(502, { 'content-type': 'text/plain; charset=utf-8', 'cache-control': 'no-store' });
        res.end('Invalid MOTD response');
        return;
      }
      const responseHeaders = { ...upstreamRes.headers };
      for (const name of ['content-encoding', 'content-length', 'transfer-encoding', 'etag', 'content-md5']) {
        delete responseHeaders[name];
      }
      responseHeaders['content-type'] = 'application/json; charset=utf-8';
      responseHeaders['content-length'] = String(body.length);
      responseHeaders['cache-control'] = 'no-store';
      res.writeHead(upstreamRes.statusCode, upstreamRes.statusMessage, responseHeaders);
      res.end(body);
    });
  });

  upstream.on('error', () => {
    if (!res.headersSent) res.writeHead(502, { 'content-type': 'text/plain; charset=utf-8' });
    res.end('Upstream unavailable');
  });
  req.pipe(upstream);
}

function handleUpgrade(req, client, head) {
  if (chatDebug) console.error(`websocket upgrade ${req.url}`);
  const upstream = net.connect(upstreamPort, upstreamHost, () => {
    const lines = [`${req.method} ${req.url} HTTP/${req.httpVersion}`];
    for (let i = 0; i < req.rawHeaders.length; i += 2) {
      lines.push(`${req.rawHeaders[i]}: ${req.rawHeaders[i + 1]}`);
    }
    upstream.write(`${lines.join('\r\n')}\r\n\r\n`);
    if (head.length) upstream.write(head);
    client.pipe(upstream);
    upstream.pipe(client);
  });
  if (chatDebug) {
    upstream.once('data', chunk => console.error(`websocket upstream first ${chunk.subarray(0, 256).toString('latin1').replace(/[\r\n]/g, ' ')}`));
    upstream.on('close', hadError => console.error(`websocket upstream close error=${hadError}`));
    client.on('close', hadError => console.error(`websocket client close error=${hadError}`));
  }
  upstream.on('error', error => { if (chatDebug) console.error(`websocket upstream error ${error.code || error.name}`); client.destroy(); });
  client.on('error', error => { if (chatDebug) console.error(`websocket client error ${error.code || error.name}`); upstream.destroy(); });
}

const server = http.createServer(handleRequest);
const legacyServer = http.createServer(handleRequest);
server.on('upgrade', handleUpgrade);
legacyServer.on('upgrade', handleUpgrade);
server.listen(listenPort, listenHost, () => {
  console.log(`HTTP proxy listening on ${listenHost}:${listenPort}, upstream ${upstreamHost}:${upstreamPort}`);
});
legacyServer.listen(legacyListenPort, listenHost, () => {
  console.log(`Legacy HTTP/WebSocket proxy listening on ${listenHost}:${legacyListenPort}, upstream ${upstreamHost}:${upstreamPort}`);
});

for (const signal of ['SIGTERM', 'SIGINT']) {
  process.on(signal, () => server.close(() => legacyServer.close(() => process.exit(0))));
}
