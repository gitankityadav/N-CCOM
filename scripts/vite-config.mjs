import { loadEnv } from 'vite';
import react from '@vitejs/plugin-react';
import { isIP } from 'node:net';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

export const projectRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');

const required = (env, name) => {
  const value = env[name]?.trim();
  if (!value) throw new Error(`Missing required environment variable: ${name}`);
  return value;
};

export function resolveApiUrl(backendHost, backendPort, configuredApiUrl = '') {
  const urlHost = isIP(backendHost) === 6 ? `[${backendHost}]` : backendHost;
  const apiUrl = configuredApiUrl?.trim() || `http://${urlHost}:${backendPort}`;
  try { new URL(apiUrl); } catch { throw new Error('VITE_API_URL must be an absolute URL when provided.'); }
  return apiUrl;
}

/** Where the browser sends API calls. Blank or "same-origin": the page's own origin, which proxies /api to the backend,
 *  so the site works unchanged on 127.0.0.1, a LAN address or a public tunnel. Otherwise an absolute URL. */
export const SAME_ORIGIN = 'same-origin';
export function browserApiUrl(configuredApiUrl = '') {
  const value = configuredApiUrl?.trim() || SAME_ORIGIN;
  if (value === SAME_ORIGIN) return value;
  try { new URL(value); } catch { throw new Error('VITE_API_URL must be "same-origin" or an absolute URL.'); }
  return value;
}

/** Extra host names the server answers to (Vite rejects unknown Host headers). Comma separated; ".example.com" covers subdomains. */
export function allowedHosts(value = '') {
  return value.split(',').map(h => h.trim()).filter(Boolean);
}

/** Headers for the served build. A production web server must send the same set; see docs/DEPLOYMENT_READINESS.md. */
export function securityHeaders(apiUrl = SAME_ORIGIN) {
  const apiOrigin = apiUrl === SAME_ORIGIN ? '' : ` ${new URL(apiUrl).origin}`;
  const csp = {
    'default-src': "'self'", 'script-src': "'self'", 'style-src': "'self' 'unsafe-inline'", 'font-src': "'self' data:", 'object-src': "'none'", 'base-uri': "'self'", 'form-action': "'self'", 'frame-ancestors': "'none'",
    'img-src': "'self' data: blob: https://tile.openstreetmap.org https://*.basemaps.cartocdn.com", 'media-src': "'self' blob:",
    'connect-src': `'self'${apiOrigin} https://api.open-meteo.com https://geocoding-api.open-meteo.com https://router.project-osrm.org`,
  };
  return {
    'Content-Security-Policy': Object.entries(csp).map(([k, v]) => `${k} ${v}`).join('; '),
    'X-Content-Type-Options': 'nosniff', 'X-Frame-Options': 'DENY', 'Referrer-Policy': 'strict-origin-when-cross-origin', 'Permissions-Policy': 'camera=(self), microphone=(self), geolocation=(self)',
  };
}

export function createViteConfig(mode) {
  const env = loadEnv(mode, projectRoot, '');
  const secretLike = Object.keys(env).find(name => /^VITE_.*(?:API_KEY|SECRET|PASSWORD|DATABASE|TOKEN)/i.test(name));
  if (secretLike) throw new Error(`Refusing to expose secret-like frontend environment variable: ${secretLike}.`);
  const host = required(env, 'FRONTEND_HOST');
  const port = Number(required(env, 'FRONTEND_PORT'));
  const backendHost = required(env, 'BACKEND_HOST');
  const backendPort = Number(required(env, 'BACKEND_PORT'));
  if (!Number.isInteger(port) || port < 1 || port > 65535) throw new Error('FRONTEND_PORT must be an integer between 1 and 65535.');
  if (!Number.isInteger(backendPort) || backendPort < 1 || backendPort > 65535) throw new Error('BACKEND_PORT must be an integer between 1 and 65535.');
  const backendUrl = resolveApiUrl(backendHost, backendPort);
  const apiUrl = browserApiUrl(env.VITE_API_URL);
  // xfwd tells the API the real caller's address; the API trusts it only when the proxy itself is on this computer.
  const proxy = apiUrl === SAME_ORIGIN ? { '/api': { target: backendUrl, changeOrigin: false, xfwd: true } } : undefined;
  const hosts = allowedHosts(env.FRONTEND_ALLOWED_HOSTS);
  return {
    configFile: false,
    root: projectRoot,
    envDir: projectRoot,
    plugins: [react()],
    server: { host, port, strictPort: true, proxy, allowedHosts: hosts },
    preview: { host, port, strictPort: true, proxy, allowedHosts: hosts, headers: securityHeaders(apiUrl) },
    define: { 'import.meta.env.VITE_API_URL': JSON.stringify(apiUrl) },
  };
}
