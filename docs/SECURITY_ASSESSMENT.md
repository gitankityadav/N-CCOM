# Security assessment

Date: 23 December 2026. Scope: this code, run locally with synthetic data. This is an engineering review with automated checks. It is not a penetration test or certification, and it does not show that the application is free of weaknesses.

## Do this first

The handover ZIP you sent me contained items that should not be shared:

- a real `.env` file with database and session secrets,
- the PostgreSQL data folder and its administrator password,
- a Chrome browser profile, which can hold sign-in cookies,
- a Git history with old plaintext demonstration passwords,
- a database dump.

**Change those passwords and secrets, sign out of any account used in that browser profile, and tell anyone who received the ZIP.** None of these items is in the new ZIP. I did not open or use the browser profile, and I did not use the secrets.

## Findings

| # | Vulnerability | Severity | Component | How it was checked | Fix | Test result | Remaining risk |
|---|---|---|---|---|---|---|---|
| 1 | Secrets and browser profile in the handover package | High | Packaging | File review | Excluded; scan before packaging | New ZIP scanned, none found | Old copies still exist until you rotate |
| 2 | Shared demonstration passwords in source history | High | Accounts | File review | New random passwords, Argon2id hashes, rotation command | Hash-only store confirmed | Temporary passwords are in one document, as you asked |
| 3 | Unlimited sign-in attempts | High | `/api/auth/login` | Repeated wrong passwords | 5 per account and 30 per address in 5 minutes | Probe: 429 from the sixth attempt | Counts are in memory, one process |
| 4 | Sign-out did not end the session on the server | Medium | Sessions | Reuse of the token | Token id is revoked in the database | Probe: 401 after sign-out | None known |
| 5 | A disabled account could keep working | Medium | Sessions | Browser test | Checked on every request | Passed | None known |
| 6 | Device tokens in web addresses reached the access log | Medium | Bedside pages | Log review | Redacted before writing | Unit test and log check | A proxy in front of the API would need the same rule |
| 7 | Some routes checked input before the session | Low | Original routes | Probe of every route | First gate refuses calls without a session | 94 routes refuse | None known |
| 8 | No security headers or body limit | Medium | API, website | Header check | Headers, content security policy, 1 MB limit | Probe passed | Your production web server must send the website headers |
| 9 | Access to other hospitals’ or nurses’ records by changing an id | High if present | Command API | Cross-scope requests | Scope is applied in every query | Refused with 403 or 404 | Original `/api/data` keeps its own policy-based limits |
| 10 | SQL injection | High if present | Queries | Static scan, attack strings | Values are always parameters | Treated as text | The static scan lists 37 text-built queries. I reviewed them: only fixed fragments are inserted |
| 11 | Formula injection in exported CSV | Low | Audit export | Review | Risky cells are quoted | Code review only | None known |
| 12 | Prompt injection through records | Medium | Gemini | Tests with a stand-in | Evidence marked as data, fixed schema, reference check, no write tools | Bad answers refused | A model can still be misled in wording, so people decide |
| 13 | `xlsx` 0.18.5: prototype pollution and denial of service | High | Dataset importer | `npm audit` | No fixed npm release | Used only by a local command on the supplied workbook | Do not import workbooks from others with it |
| 14 | `esbuild` and `vite` advisories | Moderate and critical | Build tool | `npm audit` | Upgraded to Vite 7 | 0 vulnerabilities | None known |
| 15 | Google Fonts loaded from Google | Low | Website | Review | Fonts are bundled | No external font call | None |
| 16 | Session token in browser storage | Medium | Website | Review | Strict content policy, no unsafe HTML | Test finds none | Script injection would expose it. Use secure cookies in production |

## Open risks

- No multi-factor or single sign-on.
- The audit log is append-only by design of the application, not by database permission.
- The patient device simulator lists synthetic patients without a sign-in. It works only in local development with `CARECOMPASS_ENABLE_PATIENT_SIMULATOR=true`, and is off in production.
- Traffic is plain HTTP on this computer. Any other use needs HTTPS.
- Sign-in throttling can be used to lock a known account name for five minutes.

## Network exposure

| Service | Address | Reachable from the network |
|---|---|---|
| PostgreSQL | 127.0.0.1:55432 | No |
| API | 127.0.0.1:8000 | No |
| Website | 127.0.0.1:5173 | No |

I listed the listening ports on the test computer: all three were bound to 127.0.0.1 only. The probe repeats this check from the network address.

Outgoing connections: Gemini when enabled, Open-Meteo from the API, and OpenStreetMap map images from the browser. Classic view also uses CARTO, Open-Meteo place search and the OSRM demonstration router.

## Tools and results

| Check | Result |
|---|---|
| `tests/security/probe.py` | 22 passed |
| `pip-audit` on runtime requirements | No known vulnerabilities |
| `npm audit`, website | 0 vulnerabilities |
| `npm audit`, `server/` | 1 high (`xlsx`) |
| Bandit | No high-severity issue. Medium: text-built SQL and URL opening, reviewed. Low: subprocess and ignored errors, reviewed |
| Secret search in the browser code and ZIP | None found |
