import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import http from 'node:http';
import { after, before, describe, it } from 'node:test';
import { fileURLToPath } from 'node:url';
import path from 'node:path';
import { createApp } from './app.js';

const srcDir = path.dirname(fileURLToPath(import.meta.url));

function listen(server) {
  return new Promise(resolve => server.listen(0, '127.0.0.1', () => resolve(`http://127.0.0.1:${server.address().port}`)));
}

describe('Express gateway (M1: unauthenticated direct-database API retired)', () => {
  const received = [];
  let upstream, gateway, upstreamUrl, gatewayUrl;

  before(async () => {
    // Stand-in for FastAPI: rejects requests without a bearer token, like the real service.
    upstream = http.createServer((req, res) => {
      let body = '';
      req.on('data', chunk => { body += chunk; });
      req.on('end', () => {
        received.push({ method: req.method, url: req.url, headers: req.headers, body });
        const status = req.headers.authorization ? 200 : 401;
        res.writeHead(status, { 'content-type': 'application/json', 'x-request-id': 'upstream-id' });
        res.end(JSON.stringify(status === 200 ? { ok: true } : { detail: 'Sign in required' }));
      });
    });
    upstreamUrl = await listen(upstream);
    gateway = createApp({ apiHost: upstreamUrl, logRequests: false }).listen(0, '127.0.0.1');
    await new Promise(resolve => gateway.once('listening', resolve));
    gatewayUrl = `http://127.0.0.1:${gateway.address().port}`;
  });

  after(() => { gateway?.close(); upstream?.close(); });

  it('forwards former direct-database routes to FastAPI instead of answering them', async () => {
    for (const [method, route] of [['GET', '/api/data/patients?limit=5'], ['PATCH', '/api/data/patients/PAT1'], ['POST', '/api/data/resilience_alerts'], ['GET', '/api/summary'], ['POST', '/api/scenarios/SCN2/execute']]) {
      received.length = 0;
      const response = await fetch(gatewayUrl + route, { method, headers: { 'content-type': 'application/json' }, body: method === 'GET' ? undefined : '{}' });
      assert.equal(response.status, 401, `${method} ${route} must require a FastAPI session`);
      assert.equal(received.length, 1);
      assert.equal(received[0].url, route);
      assert.equal(received[0].method, method);
    }
  });

  it('forwards the bearer token but never client-supplied identity headers', async () => {
    received.length = 0;
    const response = await fetch(gatewayUrl + '/api/data/risk_register/RSK-1', {
      method: 'PATCH',
      headers: { authorization: 'Bearer test-token', 'content-type': 'application/json', 'x-user-name': 'Mallory', 'x-user-role': 'Head Nurse', 'x-nurse-id': 'NUR0001' },
      body: JSON.stringify({ status: 'Closed' }),
    });
    assert.equal(response.status, 200);
    assert.equal(response.headers.get('x-request-id'), 'upstream-id');
    const forwarded = received[0].headers;
    assert.equal(forwarded.authorization, 'Bearer test-token');
    assert.equal(forwarded['x-user-name'], undefined);
    assert.equal(forwarded['x-user-role'], undefined);
    assert.equal(forwarded['x-nurse-id'], undefined);
    assert.deepEqual(JSON.parse(received[0].body), { status: 'Closed' });
  });

  it('reports an unavailable upstream without internal detail', async () => {
    const offline = createApp({ apiHost: 'http://127.0.0.1:9', logRequests: false, fetchImpl: async () => { throw new Error('connect ECONNREFUSED secret-host'); } }).listen(0, '127.0.0.1');
    await new Promise(resolve => offline.once('listening', resolve));
    try {
      const response = await fetch(`http://127.0.0.1:${offline.address().port}/api/data/patients`);
      assert.equal(response.status, 503);
      assert.doesNotMatch(await response.text(), /secret-host|ECONNREFUSED/);
    } finally { offline.close(); }
  });

  it('has no database client in the gateway', () => {
    for (const file of ['app.js', 'index.js']) {
      const source = readFileSync(path.join(srcDir, file), 'utf8');
      assert.doesNotMatch(source, /from 'pg'|new Pool|pool\.query/, file);
    }
  });
});
