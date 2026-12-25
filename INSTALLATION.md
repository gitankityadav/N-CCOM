# Installation

[QUICK_START.md](QUICK_START.md) is the short version. This page explains what happens and what to do when a step needs help.

## Supported environment

| Item | Supported |
|---|---|
| Operating system | Windows 10/11 (primary). macOS and Linux work with the same commands |
| Node.js | 20.19+, 22.12+ or newer |
| Python | 3.11 or newer (3.12 tested) |
| PostgreSQL | 16 or newer (18 tested). Only its programs are used; NCCOM runs its own private server |
| Disk | About 1.5 GB after the first run (packages, Python environment, database) |
| Network | Needed on the first run for packages. Live weather, road routing, map tiles and Gemini also need it; everything else works offline |

Docker, a cloud account and a Google key are **not** needed to run NCCOM locally.

## Steps

1. Install Node.js, Python and PostgreSQL. When installing Python, tick **Add python.exe to PATH**. Open a new terminal afterwards so the new PATH is used.
2. Extract the ZIP or clone the repository into a folder whose path you can write to, for example `C:\Projects\NCCOM`.
3. Open that folder in VS Code and run `npm run local` in its terminal. Nothing else: the command installs the packages itself.

## What `npm run local` creates

| Path | Content | In Git? |
|---|---|---|
| `.env` | Settings, created from `.env.example` with random `DB_PASSWORD` and `CARECOMPASS_SESSION_SECRET` | No |
| `node_modules/`, `server/node_modules/` | Website and data-import packages | No |
| `backend/.venv/` | Python environment for the API | No |
| `.local/postgres/` | The private PostgreSQL server and its data | No |
| `.local/auth/` | Hashed demo accounts and `DEMO_PASSWORDS.md` (plain passwords for this computer) | No |
| `.local/services/` | Logs of the API and website, and the ids of the processes it started | No |
| `dist/` | The built website | No |

Existing values in `.env` are never replaced. When a newer `.env.example` adds settings, `npm run local` appends them (secrets excepted) and says so.

## Commands

| Command | What it does |
|---|---|
| `npm run local` | Prepare whatever is missing and start everything. Safe to repeat |
| `npm run local:check` | Report database, API, website, migrations, agents, weather and routing. Exit code 1 if something is broken |
| `npm run local:check -- --gemini` | Also send one small real request to the configured Gemini provider |
| `npm run local:stop` | Stop the API and website |
| `npm run local:stop -- --all` | Also stop the private PostgreSQL server |
| `npm test` | Frontend and gateway tests |
| `npm run test:backend` | Backend tests, in a separate disposable database |
| `python tests/e2e/run_e2e.py` | Browser tests against the running application (needs Playwright, see TESTING below) |

## Company networks

If packages do not install, set the proxy for the terminal first, for example `set HTTPS_PROXY=http://proxy.example:8080`, then run `npm run local` again. If security software blocks `node_modules\@esbuild`, ask IT to allow it for this folder.

## TESTING (optional)

The browser tests use Playwright for Python:

```powershell
backend\.venv\Scripts\python.exe -m pip install playwright
backend\.venv\Scripts\python.exe -m playwright install chromium
backend\.venv\Scripts\python.exe tests\e2e\run_e2e.py
```

They sign in with the accounts in `.local\auth\DEMO_PASSWORDS.md` and change records in the database they run against.
