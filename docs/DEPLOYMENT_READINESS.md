# Deployment readiness

**Status: ready for local demonstration. Not ready for production or real patient data.** Nothing was deployed, pushed, committed or published while building this version.

## Needed before a shared test environment

| Item | State |
|---|---|
| Your approval to deploy | Needed |
| HTTPS in front of the API and website | Not included |
| Website security headers, as in `securityHeaders` in `scripts/vite-config.mjs` | Set them on the web server |
| Real accounts. With `NODE_ENV=production`, demonstration accounts are refused, so nobody can sign in until an identity provider is connected | Not included |
| Managed PostgreSQL with `PGSSLMODE=require` or stronger | Not included |
| Rotate every secret from the handover ZIP | Your action |
| Remove the unused `/patient` simulator | Off automatically in production |

## Needed before production

- Single sign-on and multi-factor sign-in, and secure cookies instead of browser storage.
- Shared sign-in throttling and a job queue before running more than one API process.
- Database permissions that stop changes to `audit_log`, plus retention rules and backups with restore tests.
- Monitoring and alerting.
- Clinical, biomedical and legal approval of all rules, limits and wording. Assess whether medical-device rules apply.
- Privacy review, and an agreement that covers health data with every service that receives it.
- An independent penetration test, an accessibility audit and load tests.
- Resolve the open items in IP_AND_ASSET_REVIEW.md.

## Settings that must change

`NODE_ENV=production`, `CARECOMPASS_LOCAL_DATABASE_ONLY=false`, `CARECOMPASS_ENABLE_PATIENT_SIMULATOR=false`, a new `CARECOMPASS_SESSION_SECRET`, `CORS_ORIGINS` with your address, `VITE_API_URL` at build time.

Deploy `shared/access-policy.json` with the API, and run `backend/scripts/migrate.py` before starting it.
