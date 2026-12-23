# Care Compass

One workspace for patient care, medical devices, service and supply. Each role signs in on the same page and gets its own dashboard, records and AI agents.

> Demonstration system with synthetic records. It is not a medical device and must not be used for clinical decisions.

## Start on Windows

You need [Node.js 22.12 or newer](https://nodejs.org), [Python 3.11 or newer](https://www.python.org/downloads/) and [PostgreSQL 16 or newer](https://www.postgresql.org/download/windows/). Then, in the project folder:

```powershell
npm install
npm run local
```

The first start creates `.env` with random secrets, prepares Python, creates a private PostgreSQL server for this project and loads the dataset. Your browser then opens http://127.0.0.1:5173. Sign in with an account from [docs/DEMO_LOGIN_CREDENTIALS.md](docs/DEMO_LOGIN_CREDENTIALS.md). The first start gives every account a random password and writes them to `.local/auth/DEMO_PASSWORDS.md` on your computer; no password is stored in the repository.

| Command | What it does |
|---|---|
| `npm run local:check` | Reports whether the database, API and website work |
| `npm run local:stop` | Stops the API and website. Add `-- --all` to stop PostgreSQL too |
| `npm test` | Runs the frontend and gateway tests |
| `npm run test:backend` | Runs the backend tests in a separate, disposable database |

Everything works without Google credentials: agents then use rules only and say so. To turn on Gemini, follow [docs/GEMINI_VERTEX_AI_SETUP.md](docs/GEMINI_VERTEX_AI_SETUP.md).

## Find your way

| Folder | Content |
|---|---|
| `src/command/` | The unified application |
| `src/App.jsx`, `src/components/`, `src/pages/` | The original interface, kept as “Classic view” and for bedside device pages |
| `backend/app/command/` | Agents, workflow engine, gap radars, weather, administration |
| `backend/app/routes/` | The original API, kept |
| `backend/migrations/` | Database changes made after the original schema |
| `server/` | Schema, dataset, importer and the optional Express gateway |
| `shared/access-policy.json` | The one place that defines roles, screens, agents and approvals |
| `docs/` | Documentation. Start with [FINAL_IMPLEMENTATION_REPORT.md](docs/FINAL_IMPLEMENTATION_REPORT.md) and [KNOWN_LIMITATIONS.md](docs/KNOWN_LIMITATIONS.md) |
| `docs/original/` | Documents from the handover, unchanged except for one removed personal address. Some no longer match the code |
