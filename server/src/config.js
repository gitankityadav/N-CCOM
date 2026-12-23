import dotenv from 'dotenv';
import { isIP } from 'node:net';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const repoRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..');
dotenv.config({ path: path.join(repoRoot, '.env'), override: false });

function required(name) {
  const value = process.env[name]?.trim();
  if (!value) throw new Error(`Missing required environment variable: ${name}`);
  if (value.startsWith('replace-with-')) throw new Error(`${name} still contains the .env.example placeholder; set a local value in root .env.`);
  return value;
}

function formatDatabaseUrlHost(host) {
  return isIP(host) === 6 ? `[${host}]` : host;
}

function normalizedUrlHostname(url) {
  return url.hostname.startsWith('[') && url.hostname.endsWith(']')
    ? url.hostname.slice(1, -1)
    : url.hostname;
}

const dbHost = required('DB_HOST');
const dbPort = Number(required('DB_PORT'));
const dbName = required('DB_NAME');
const dbUser = required('DB_USER');
const dbPassword = required('DB_PASSWORD');
const suppliedDatabaseUrl = process.env.DATABASE_URL?.trim() || '';
if (!Number.isInteger(dbPort) || dbPort < 1 || dbPort > 65535) throw new Error('DB_PORT must be an integer between 1 and 65535.');

let databaseUrl = suppliedDatabaseUrl;
if (databaseUrl) {
  const error = 'DATABASE_URL must be a PostgreSQL URL matching DB_HOST, DB_PORT, DB_NAME, DB_USER and DB_PASSWORD.';
  try {
    const target = new URL(databaseUrl);
    const username = decodeURIComponent(target.username);
    const password = decodeURIComponent(target.password);
    const targetPort = target.port ? Number(target.port) : 5432;
    if (!['postgres:', 'postgresql:'].includes(target.protocol)
      || normalizedUrlHostname(target) !== dbHost
      || targetPort !== dbPort
      || decodeURIComponent(target.pathname.slice(1)) !== dbName
      || username !== dbUser
      || password !== dbPassword) {
      throw new Error(error);
    }
  } catch {
    throw new Error(error);
  }
} else {
  databaseUrl = `postgresql://${encodeURIComponent(dbUser)}:${encodeURIComponent(dbPassword)}@${formatDatabaseUrlHost(dbHost)}:${dbPort}/${encodeURIComponent(dbName)}`;
}

export const config = {
  repoRoot,
  databaseUrl,
  dbHost, dbPort, dbName, dbUser, dbPassword,
  pgSslMode: required('PGSSLMODE'),
  backendHost: required('BACKEND_HOST'),
  backendPort: Number(required('BACKEND_PORT')),
  nodeHost: required('NODE_HOST'),
  nodePort: Number(required('NODE_PORT')),
  frontendHost: required('FRONTEND_HOST'),
  frontendPort: Number(required('FRONTEND_PORT')),
  apiHost: new URL(`http://${required('BACKEND_HOST')}:${required('BACKEND_PORT')}`).origin,
  corsOrigins: [
    ...(process.env.CORS_ORIGINS || '').split(',').map(value => value.trim()).filter(Boolean),
    `http://${required('FRONTEND_HOST')}:${required('FRONTEND_PORT')}`,
    ...(new Set(['localhost', '127.0.0.1']).has(process.env.FRONTEND_HOST?.trim())
      ? [`http://localhost:${required('FRONTEND_PORT')}`, `http://127.0.0.1:${required('FRONTEND_PORT')}`]
      : []),
  ],
  localDatabaseOnly: (process.env.CARECOMPASS_LOCAL_DATABASE_ONLY || 'true').toLowerCase() === 'true',
  nodeEnv: process.env.NODE_ENV?.trim() || 'development',
};
for (const name of ['backendPort', 'frontendPort', 'nodePort']) {
  if (!Number.isInteger(config[name]) || config[name] < 1 || config[name] > 65535) throw new Error(`${name} must be an integer between 1 and 65535.`);
}
if (config.localDatabaseOnly) {
  const target = new URL(config.databaseUrl);
  const targetHost = normalizedUrlHostname(target);
  if (!['127.0.0.1', 'localhost', '::1'].includes(targetHost) || targetHost !== dbHost || (target.port ? Number(target.port) : 5432) !== dbPort || decodeURIComponent(target.pathname.slice(1)) !== dbName) {
    throw new Error('DATABASE_URL must match DB_HOST, DB_PORT and DB_NAME while CARECOMPASS_LOCAL_DATABASE_ONLY=true.');
  }
}
