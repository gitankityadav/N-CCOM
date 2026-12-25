# NCCOM (Care Compass)

One workspace for patient care, medical devices, service and supply. Each role signs in on the same page and gets its own dashboard, records and AI agents.

> Demonstration system with synthetic records. It is not a medical device and must not be used for clinical decisions.

## What it does

Eight roles (Patient Care Coordinator, Clinical Care Nurse, Head Nurse, Healthcare Command Lead, Biomedical Engineer Manager, MedTech Vendor Service Manager, Logistics & Supply Chain Manager, Administrator) each get their own dashboards over one shared, synthetic dataset: patients, nurses, visits, medical devices, recalls, service tickets, shipments and hospitals. **24 agents** (17 rules + Gemini, 7 rules only) and **5 workflows** (missed therapy and nurse matching, equipment request, device failure, device recall, weather disruption) propose actions; a person approves every change, and everything is audited. Live weather (Open-Meteo), road routing (OSRM) and maps (OpenStreetMap) support the field and logistics screens.

## Architecture and technology

```
Browser ── http://127.0.0.1:5173 ──> Website (React 18 + Vite 7 build, Leaflet maps)
                                       │ forwards /api
                                       ▼
                                     API (Python 3.12, FastAPI, 24 agents, workflow engine)
                                       ├─ PostgreSQL 16+ (private server in .local/, port 55432)
                                       ├─ Gemini: Developer API or Vertex AI (optional)
                                       └─ Open-Meteo weather, OSRM routing (internet)
```

Everything listens on 127.0.0.1 only. Roles, screens, agents and approval gates are defined once in `shared/access-policy.json` and enforced by the API.

## Run it: one command

### 1. Install the prerequisites (once)

| Program | Version | Notes |
|---|---|---|
| [Node.js](https://nodejs.org) | 22.12+ (or 20.19+) | LTS installer, default options |
| [Python](https://www.python.org/downloads/) | 3.11 or newer | Tick **Add python.exe to PATH** |
| [PostgreSQL](https://www.postgresql.org/download/windows/) | 16 or newer | Default folder. Only its programs are used: NCCOM creates and runs its own private database server, so you set nothing up in PostgreSQL. You may untick pgAdmin and Stack Builder |

Open a **new** PowerShell window after installing, so the new programs are found.

### 2. Download and extract

On GitHub choose **Code → Download ZIP**, extract it to a short path such as `C:\NCCOM`, and open that folder in PowerShell (or in VS Code: **File → Open Folder**, then **Terminal → New Terminal**).

### 3. Start

```powershell
npm.cmd run local
```

(`npm run local` is the same; `npm.cmd` avoids PowerShell's script-execution policy blocking `npm.ps1`.)

The first run takes a few minutes and needs internet for the packages. It checks the prerequisites, creates `.env` with random secrets, installs the website and Python packages, creates the private PostgreSQL server, loads the schema, the synthetic dataset (92,737 rows) and the migrations, creates the demo accounts, starts the API and website, checks their health and opens http://127.0.0.1:5173. Later runs take seconds. Running it again never deletes data.

### 4. Sign in

User names and roles: [docs/DEMO_LOGIN_CREDENTIALS.md](docs/DEMO_LOGIN_CREDENTIALS.md). The first start gives every account a new random password and writes them to `.local\auth\DEMO_PASSWORDS.md` on your computer only; no password is stored in the repository.

### Everyday commands

| Command | What it does |
|---|---|
| `npm.cmd run local:check` | Health of database, API, website, migrations, agents, weather and routing |
| `npm.cmd run local:check -- --gemini` | Also sends one real request to the configured Gemini provider and names the provider |
| `npm.cmd run local:stop` | Stops the API and website. Add `-- --all` to stop PostgreSQL too |
| `npm.cmd test` | Frontend and gateway tests |
| `npm.cmd run test:backend` | Backend tests in a separate, disposable database |

## What needs internet or a key

| Feature | Needs | Without it |
|---|---|---|
| First installation | Internet (npm and pip packages) | Cannot install |
| Gemini reasoning for 17 agents and Ask Care Compass | A Gemini Developer API key or Vertex AI (see [AI_PROVIDER_CONFIGURATION.md](AI_PROVIDER_CONFIGURATION.md)) | Agents use their rules and are labelled "Rules only"; everything else works |
| Weather | Internet (Open-Meteo, no key) | The screen says weather is unavailable and offers clearly labelled demonstration presets |
| Road distance and drive time | Internet (OSRM demo server, no key) | Labelled straight-line estimates |
| Map images | Internet (OpenStreetMap tiles) | Positions without the background map |

## Documentation

| Read | For |
|---|---|
| [QUICK_START.md](QUICK_START.md) | Download, open in VS Code, run |
| [INSTALLATION.md](INSTALLATION.md) | Prerequisites, what the start command creates, company networks, browser tests |
| [DATABASE_SETUP.md](DATABASE_SETUP.md) | Local database, migrations, separation of development, test and production |
| [ENVIRONMENT_CONFIGURATION.md](ENVIRONMENT_CONFIGURATION.md) | Every setting in `.env` |
| [AI_PROVIDER_CONFIGURATION.md](AI_PROVIDER_CONFIGURATION.md) | Gemini Developer API, Vertex AI express mode, Vertex AI with ADC; verifying the provider |
| [TROUBLESHOOTING.md](TROUBLESHOOTING.md) | Common problems and fixes |
| [DEPLOYMENT_HANDOVER.md](DEPLOYMENT_HANDOVER.md) | Google Cloud: Cloud Run, Cloud SQL, Vertex AI, Secret Manager, monitoring |
| [SECURITY.md](SECURITY.md) | Secrets, controls in place, what production still needs |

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
| `deploy/` | Container files and Cloud Build configuration for Google Cloud (see DEPLOYMENT_HANDOVER.md) |
| `docs/` | Detailed documentation. Start with [FINAL_IMPLEMENTATION_REPORT.md](docs/FINAL_IMPLEMENTATION_REPORT.md) and [KNOWN_LIMITATIONS.md](docs/KNOWN_LIMITATIONS.md) |
| `docs/original/` | Documents from the handover, unchanged except for one removed personal address and two redacted personal folder paths. Some no longer match the code |
