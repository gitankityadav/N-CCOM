# Care Compass local startup

## One root configuration file

If root `.env` does not exist, copy `.env.example` to `.env`, then edit it. Preserve any existing `.env`. Do not create runtime-specific env files. The Vite, FastAPI, Node and PowerShell tools read the same root configuration.

The default isolated local setup uses `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, and `DB_PASSWORD`. For an existing isolated database, keep `DB_PASSWORD` aligned with its app role password; older setups stored that value in the ignored `.local\postgres\app-password` file. To change the password, stop the isolated PostgreSQL process so setup can synchronize the role before startup. `BACKEND_HOST` and `BACKEND_PORT` configure FastAPI. `FRONTEND_HOST` and `FRONTEND_PORT` configure Vite. `LOCAL_CHECK_HOST` is used for local health checks when the relevant backend or frontend bind host is a wildcard address (`0.0.0.0` or `::`). Leave `VITE_API_URL` empty to follow the configured backend host and port; set it only when the browser should use a separate API proxy. `CORS_ORIGINS` accepts additional origins; the configured frontend origin is added automatically.

`POSTGRES_BIN` points to the installed PostgreSQL utilities. The startup script uses `DB_HOST` and `DB_PORT` when it initializes the isolated cluster. Changing `DB_PORT` in `.env` does not rewrite an already initialized PostgreSQL cluster: stop that cluster and update `.local\postgres\data\postgresql.conf` (`port` and, if needed, `listen_addresses`) before restarting it.

## Development safeguards

- Do not reset, recreate, reimport or overwrite the existing local database without explicit authorization.
- Preserve existing application functionality and build incrementally.
- Do not modify protected branches, other worktrees or staged handover copies.
- Do not commit without explicit authorization.

## Start

From the repository root, run:

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
# Edit .env and replace the example DB_PASSWORD and CARECOMPASS_SESSION_SECRET.
npm run local
```

Startup initializes the isolated PostgreSQL cluster if needed, applies the schema and synthetic seed on first-time database creation, verifies the configured database, then starts FastAPI and Vite. If an existing database is missing its seed marker, setup stops instead of automatically importing or normalizing existing data. Startup does not connect to a remote/shared database. The startup terminal remains open while services run.

## Stop and check

```powershell
npm run local:stop
npm run local:check
```

Stop affects only the managed FastAPI and Vite listener processes. PostgreSQL remains running and its data is preserved. `npm run local:check` checks the database, backend, frontend and patient simulator.

## Alternate ports

Edit `DB_PORT`, `BACKEND_PORT`, or `FRONTEND_PORT` in the root `.env`. The frontend API URL follows `BACKEND_HOST` and `BACKEND_PORT` while `VITE_API_URL` is blank, and CORS follows the frontend host and port. For an already initialized PostgreSQL cluster, also update the server-side `postgresql.conf` as described above; a client-side env change cannot move a running database listener.

## Troubleshooting

- If a configured app port is occupied, startup refuses to stop an unmanaged process. Inspect the owning process, then choose another configured port or stop that process yourself.
- PostgreSQL logs and isolated data are under `.local\postgres`; do not delete the data directory or password files to troubleshoot.
- Backend and frontend logs are under `.local\services`.
- Do not put database or provider secrets in `VITE_*` variables. `.env` is ignored by Git; `.env.example` is tracked.
