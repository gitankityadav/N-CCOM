# Public demonstration link with ngrok

Care Compass runs on this computer. ngrok gives it a public `https://` address so reviewers can open it from anywhere.

## How it is exposed

```
reviewer's browser ──https──▶ ngrok ──▶ website 127.0.0.1:5173 ──/api──▶ API 127.0.0.1:8000 ──▶ PostgreSQL 127.0.0.1:55432
```

- Only the website port is forwarded. The website's server passes `/api` requests to the API on this computer, so the page and its API share one public address.
- The API port and PostgreSQL are never reachable from outside.
- Sign-in, roles and record-level permissions work exactly as they do locally.
- The internal readiness report (`/api/health/integrations`) answers only on this computer. Through the public address it returns 404.
- Login throttling and the audit trail record the visitor's real address, not 127.0.0.1.

## One-time setup

1. Create a free account at https://dashboard.ngrok.com/signup.
2. Open https://dashboard.ngrok.com/get-started/your-authtoken and copy your authtoken.
3. In your own terminal (not in a chat, a document or this project), run:

   ```
   ngrok config add-authtoken <your token>
   ```

   ngrok stores the token in its own settings file (`%LOCALAPPDATA%\ngrok\ngrok.yml`), not in this project. The scripts never read or print it.
4. Optional, but recommended so the link never changes:
   1. Open https://dashboard.ngrok.com/domains and copy your free static domain (for example `something.ngrok-free.app`).
   2. Put it in `.env` as `NGROK_DOMAIN=something.ngrok-free.app`.

ngrok is installed with `winget install Ngrok.Ngrok`. If it is somewhere else, set `NGROK_PATH`.

## Start

```
npm run local      # PostgreSQL, API and website on this computer
npm run public     # public address through ngrok; prints the link and checks it from outside
```

`npm run public` sends requests to the public address, through ngrok's servers and back. It reports:

- the website status;
- the API and database status;
- that sign-in is still required;
- that the internal report stays private.

## Stop

```
npm run local:stop          # stops the public address, the website and the API
npm run local:stop -- --all # also stops PostgreSQL
```

## Notes for the demonstration

- **ngrok notice page:** on the free plan, a first-time visitor sees an ngrok page. They press **Visit Site** once.
- **This computer must stay on:** keep it awake and online during the review.
- **Gemini:** run `npm run local:check -- --gemini` before the demo. It sends one real request and shows whether Gemini answered. If it did not, agents still work and label their answers as rule-based.
- **Accounts:** the demonstration accounts are in `docs/DEMO_LOGIN_CREDENTIALS.md`. Anyone who has the link and a password can sign in. Share the passwords only with the reviewers, and rotate them after the review with `python backend/scripts/provision_accounts.py --rotate`.
- **Recorded data:** device positions and telemetry come from the recorded dataset. The screens show their timestamps, and nothing is presented as live tracking.
- **No account needed:** `npm run public -- --cloudflare` uses a Cloudflare Quick Tunnel instead. These have no uptime guarantee, and in testing on 23 Dec 2026 their addresses repeatedly failed to resolve.
