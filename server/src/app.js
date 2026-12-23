// Care Compass optional Node gateway.
//
// This service no longer talks to PostgreSQL. Its former direct-database
// routes (/api/data, /api/summary, /api/scenarios) had no authentication, so
// every /api request is now forwarded to the FastAPI service, which verifies
// the signed session and enforces the shared role policy. Identity is taken
// only from the Authorization bearer token; client-supplied identity headers
// (X-User-Name, X-User-Role, X-Nurse-Id) are never forwarded.
import express from 'express';
import cors from 'cors';
import helmet from 'helmet';
import morgan from 'morgan';

const FORWARDED_REQUEST_HEADERS = ['authorization', 'accept', 'content-type'];
const BODYLESS_METHODS = new Set(['GET', 'HEAD']);

export function createApp({ apiHost, corsOrigins = [], fetchImpl = fetch, logRequests = true }) {
  if (!apiHost) throw new Error('createApp requires the FastAPI origin (apiHost).');
  const app = express();
  app.use(helmet());
  app.use(cors({ origin: (origin, callback) => callback(null, !origin || corsOrigins.includes(origin)) }));
  app.use(express.json({ limit: '1mb' }));
  if (logRequests) app.use(morgan('tiny'));

  async function forwardToFastApi(req, res) {
    try {
      const headers = {};
      for (const name of FORWARDED_REQUEST_HEADERS) if (req.get(name)) headers[name] = req.get(name);
      headers.accept ||= 'application/json';
      const method = req.method.toUpperCase();
      const hasBody = !BODYLESS_METHODS.has(method);
      if (hasBody) headers['content-type'] = 'application/json';
      const response = await fetchImpl(new URL(req.originalUrl, apiHost), {
        method,
        headers,
        body: hasBody ? JSON.stringify(req.body ?? {}) : undefined,
      });
      const contentType = response.headers.get('content-type') || '';
      const responseText = await response.text();
      if (!contentType.includes('application/json')) {
        return res.status(502).json({ detail: { error: 'Care Compass service returned a non-JSON response.', upstream_status: response.status } });
      }
      try { JSON.parse(responseText); } catch {
        return res.status(502).json({ detail: { error: 'Care Compass service returned malformed JSON.', upstream_status: response.status } });
      }
      for (const name of ['retry-after', 'x-request-id', 'server-timing']) {
        const value = response.headers.get(name);
        if (value) res.set(name, value);
      }
      return res.status(response.status).type('application/json').send(responseText);
    } catch {
      return res.status(503).json({ detail: { error: 'Care Compass service is unavailable.' } });
    }
  }

  // Health checks are served by FastAPI, which owns the database connection.
  app.get('/api/agent-health', (req, res) => {
    req.url = '/api/health';
    req.originalUrl = '/api/health';
    return forwardToFastApi(req, res);
  });
  app.use('/api', forwardToFastApi);
  app.get('/', (_req, res) => res.json({ service: 'Care Compass gateway', upstream: 'FastAPI', health: '/api/health' }));
  return app;
}
