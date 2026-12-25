# Database setup

## Local (automatic)

`npm run local` does all of this, and every step is safe to repeat:

1. Creates a private PostgreSQL server in `.local\postgres\data` (first run only), listening on `127.0.0.1:55432`. Its administrator password is random and stored in `.local\postgres\admin-password`.
2. Creates the application role `care_compass_app` (no superuser, no create-database rights) with the `DB_PASSWORD` from `.env`, and the database `care_compass_local`.
3. Loads `server/sql/001_care_compass_schema.sql` if the tables do not exist yet.
4. Imports the synthetic workbook `server/data/Care_Compass_Synthetic_Data.xlsx` (about 92,700 rows) if there are no devices yet, then applies `server/sql/003_normalize_icu_capacity.sql`.
5. Applies any migration in `backend/migrations/` that is not applied yet (`backend/scripts/migrate.py`), recording each in `cc_schema_migrations`.
6. Creates the demonstration accounts if they do not exist.

Startup never drops, truncates or re-imports data that is already there.

## Data

All records are **synthetic**. There is no real patient data. Each start tops up a rolling window of near-future visits and shipments (`DEMO_WINDOW_TOPPED_UP` in the audit trail) so that dashboards always have current work.

## Development, test and production are separate

| Database | Used by | Notes |
|---|---|---|
| `care_compass_local` | `npm run local` | Your working data. Never reset automatically |
| `care_compass_test` | `npm run test:backend` | Dropped and re-created by the backend tests. Destructive tests run only here |
| Production | Cloud SQL or another managed PostgreSQL | See [DEPLOYMENT_HANDOVER.md](DEPLOYMENT_HANDOVER.md). Never the local server |

With `CARECOMPASS_LOCAL_DATABASE_ONLY=true` (the default) the API refuses to start against any database that is not the one named by `DB_HOST`, `DB_PORT` and `DB_NAME` on this computer.

## Migrations

| File | Adds |
|---|---|
| `backend/migrations/001_sarah_copilot_conversations` | Short-lived Sarah conversation context |
| `backend/migrations/002_command_platform` | Workflow runs, agent steps, approvals, model calls, notifications, gap policies, requisitions, visit decisions, handover notes, revoked sessions |
| `backend/migrations/003_model_usage` | Token, tier and cost-estimate columns on the Gemini call records |

Each has an `.up.sql` and a `.down.sql`. To check the state: `npm run local:check` ("Database schema: N migrations applied"). See [docs/DATABASE_MIGRATION_GUIDE.md](docs/DATABASE_MIGRATION_GUIDE.md).

## Starting again with an empty database (destroys local data)

Only if you really want to lose your local records:

```powershell
npm run local:stop -- --all
Remove-Item -Recurse -Force .local\postgres, .local\auth
npm run local
```

This creates a new server, reloads the dataset and gives every account a new password.

## Backups of local data

```powershell
& "C:\Program Files\PostgreSQL\18\bin\pg_dump.exe" -h 127.0.0.1 -p 55432 -U care_compass_app -d care_compass_local -Fc -f nccom-backup.dump
```

The password is `DB_PASSWORD` in `.env`.
