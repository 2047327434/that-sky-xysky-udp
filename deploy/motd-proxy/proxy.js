'use strict';
const http = require('node:http');
const net = require('node:net');
const upstreamHost = process.env.UPSTREAM_HOST || '127.0.0.1';
const upstreamPort = Number(process.env.UPSTREAM_PORT || 18080);
const listenHost = process.env.LISTEN_HOST || '0.0.0.0';
const listenPort = Number(process.env.LISTEN_PORT || 80);
const legacyListenPort = Number(process.env.LEGACY_LISTEN_PORT || 25565);

// The account service re-finalizes season 31 on every home entry, which makes the
// client show the season-end message each time. Drop the finalized-season list
// until the upstream stops repeating it; every other field passes through.
function proxyRequest(req, res) {
  const intercept = req.method === 'POST' && req.url.split('?')[0] === '/account/season_finalize';
  const headers = { ...req.headers };
  if (intercept) { headers['accept-encoding'] = 'identity'; delete headers['content-length']; }
  const upstream = http.request({ host: upstreamHost, port: upstreamPort, method: req.method, path: req.url, headers }, response => {
    if (!intercept) {
      res.writeHead(response.statusCode, response.statusMessage, response.headers);
      response.pipe(res);
      return;
    }
    const chunks = [];
    response.on('data', chunk => chunks.push(chunk));
    response.on('end', () => {
      let body = Buffer.concat(chunks);
      const outHeaders = { ...response.headers };
      try {
        const payload = JSON.parse(body.toString('utf8'));
        if (Array.isArray(payload.result)) payload.result = [];
        body = Buffer.from(JSON.stringify(payload), 'utf8');
      } catch (error) {
        // Not JSON: forward the upstream body untouched.
      }
      outHeaders['content-length'] = String(body.length);
      delete outHeaders['transfer-encoding'];
      res.writeHead(response.statusCode, response.statusMessage, outHeaders);
      res.end(body);
    });
  });
  req.pipe(upstream);
  upstream.on('error', () => {
    if (!res.headersSent) res.writeHead(502, { 'content-type': 'text/plain; charset=utf-8' });
    res.end('Upstream unavailable');
  });
}

function proxyUpgrade(req, client, head) {
  const upstream = net.connect(upstreamPort, upstreamHost, () => {
    const lines = [`${req.method} ${req.url} HTTP/${req.httpVersion}`];
    for (let i = 0; i < req.rawHeaders.length; i += 2) lines.push(`${req.rawHeaders[i]}: ${req.rawHeaders[i + 1]}`);
    upstream.write(`${lines.join('\r\n')}\r\n\r\n`);
    if (head.length) upstream.write(head);
    client.pipe(upstream);
    upstream.pipe(client);
  });
  upstream.on('error', () => client.destroy());
  client.on('error', () => upstream.destroy());
}

const internalHost = process.env.INTERNAL_LISTEN_HOST || '127.0.0.1';
const binds = new Map([[listenPort, internalHost], [legacyListenPort, listenHost]]);
for (const [port, host] of binds) {
  const server = http.createServer(proxyRequest);
  server.on('upgrade', proxyUpgrade);
  server.listen(port, host, () => console.info(`HTTP/WebSocket passthrough listening on ${host}:${port}`));
}
