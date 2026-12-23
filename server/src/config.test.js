import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { describe, it } from 'node:test';
import { fileURLToPath } from 'node:url';
import path from 'node:path';

const serverRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const dbUser = 'care user@/';
const dbPassword = 'p@ss:/?#%';

function runConfig(databaseUrl, dbHost = '127.0.0.1', dbName = 'care_compass_local') {
  const env = {
    ...process.env,
    DB_HOST: dbHost,
    DB_PORT: '55432',
    DB_NAME: dbName,
    DB_USER: dbUser,
    DB_PASSWORD: dbPassword,
    PGSSLMODE: 'disable',
    BACKEND_HOST: '127.0.0.1',
    BACKEND_PORT: '8000',
    NODE_HOST: '127.0.0.1',
    NODE_PORT: '3001',
    FRONTEND_HOST: '127.0.0.1',
    FRONTEND_PORT: '5173',
    CARECOMPASS_LOCAL_DATABASE_ONLY: 'false',
  };
  if (databaseUrl === undefined) delete env.DATABASE_URL;
  else env.DATABASE_URL = databaseUrl;

  return spawnSync(process.execPath, [
    '--input-type=module',
    '--eval',
    "import('./src/config.js').then(({ config }) => console.log(config.databaseUrl))",
  ], { cwd: serverRoot, env, encoding: 'utf8' });
}

describe('DATABASE_URL credentials', () => {
  const matchingUrl = `postgresql://${encodeURIComponent(dbUser)}:${encodeURIComponent(dbPassword)}@127.0.0.1:55432/care_compass_local`;

  it('accepts URL-encoded matching credentials', () => {
    const result = runConfig(matchingUrl);
    assert.equal(result.status, 0, result.stderr);
    assert.equal(result.stdout.trim(), matchingUrl);
  });

  it('constructs the URL from DB settings when DATABASE_URL is blank', () => {
    const result = runConfig(' ');
    assert.equal(result.status, 0, result.stderr);
    assert.equal(result.stdout.trim(), matchingUrl);
  });

  it('brackets IPv6 hosts and keeps credentials and database names encoded', () => {
    const dbName = 'care compass/local';
    const ipv6Url = `postgresql://${encodeURIComponent(dbUser)}:${encodeURIComponent(dbPassword)}@[::1]:55432/${encodeURIComponent(dbName)}`;
    const generated = runConfig(' ', '::1', dbName);
    assert.equal(generated.status, 0, generated.stderr);
    assert.equal(generated.stdout.trim(), ipv6Url);

    const explicit = runConfig(ipv6Url, '::1', dbName);
    assert.equal(explicit.status, 0, explicit.stderr);
    assert.equal(explicit.stdout.trim(), ipv6Url);
  });

  it('rejects a mismatching username without exposing credentials', () => {
    const result = runConfig(matchingUrl.replace(encodeURIComponent(dbUser), 'other'));
    assert.notEqual(result.status, 0);
    assert.match(result.stderr, /DATABASE_URL must be a PostgreSQL URL matching/);
    assert.ok(!result.stderr.includes(dbPassword));
  });

  it('rejects a mismatching password without exposing credentials', () => {
    const result = runConfig(matchingUrl.replace(encodeURIComponent(dbPassword), 'wrong'));
    assert.notEqual(result.status, 0);
    assert.match(result.stderr, /DATABASE_URL must be a PostgreSQL URL matching/);
    assert.ok(!result.stderr.includes(dbPassword));
  });
});
