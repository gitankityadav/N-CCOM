# Security

NCCOM is a demonstration system with **synthetic data**. It is not a medical device, has not had a penetration test, and must not hold real patient data until the production items below are done.

## Secrets

- Secrets live only in `.env` (local) or Secret Manager (cloud). `.env`, `.local/` (database, password files, logs), `node_modules/` and Python environments are git-ignored and excluded from container builds by `.dockerignore`.
- `npm run local` generates a random database password, session secret and demo-account passwords on each new installation. No password or key is stored in the repository.
- Keys are used only by the API, never sent to the browser. The website build refuses secret-like `VITE_*` variables.
- Logs and API responses never print keys. Provider errors are reduced to a category (for example "authorization denied").
- If a key was ever pasted into a chat, an email or a ticket, rotate it.

## What is protected today

| Control | Where |
|---|---|
| Sign-in required for every API route except health checks | `backend/app/auth.py` |
| Role-based access to screens, agents, records and approval gates, enforced in the API | `shared/access-policy.json`, `backend/app/permissions.py` |
| Patient scope: nurses see only their patients; hospital roles only their hospital | API queries |
| Human approval for every change an agent proposes; the approver and reason are recorded | Workflow engine, `cc_approvals`, `audit_log` |
| Append-only audit trail of sign-ins, views, agent runs, decisions and changes | `audit_log` |
| Sign-in throttling, session expiry (default 8 h), sign-out revokes the token | API |
| Passwords hashed with Argon2 | `backend/app/demo_accounts.py` |
| Security headers and Content-Security-Policy on the website | `scripts/vite-config.mjs`, `deploy/nginx.conf.template` |
| Everything listens on 127.0.0.1 locally; PostgreSQL is never exposed. `npm run public` exposes only the website, which forwards `/api` | `scripts/local.mjs` |
| The integrations readiness report refuses forwarded (public) requests | `backend/app/main.py` |
| Demo accounts are refused when `NODE_ENV=production` | `backend/app/demo_accounts.py` |
| External services receive no patient identity: weather gets city-zone coordinates, routing gets hub and city-centre coordinates | `weather.py`, `routing.py` |

## Data sent to Gemini

When Gemini is on, agent evidence (synthetic records within the user's scope) and typed questions go to the configured Google provider. Get approval for the data and the provider before using real data.

## Before production

- Single sign-on and multi-factor sign-in (the demo account store is for local demonstrations only), and secure cookies instead of browser storage.
- Managed PostgreSQL with TLS, backups with restore tests, and database permissions that make `audit_log` append-only.
- Shared sign-in throttling before running more than one API instance.
- Clinical, biomedical, privacy and legal review of rules, limits and wording; an agreement covering health data with every provider that receives it.
- Independent penetration test, accessibility audit and load test.

See [docs/SECURITY_ASSESSMENT.md](docs/SECURITY_ASSESSMENT.md) for the detailed assessment.

## Reporting a problem

Report security issues privately to the repository owner, not in a public issue.
