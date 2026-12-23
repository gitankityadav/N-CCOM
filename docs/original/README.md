# Care Compass — complete development handoff

This folder contains the React/Vite application, the supplied synthetic workbook, the approved PostgreSQL schema migration, a workbook-to-PostgreSQL importer, and the source reference documents.

## Source-of-truth assets included
- `server/data/Care_Compass_Synthetic_Data.xlsx` — full 32-sheet synthetic workbook.
- `docs/reference/Care_Compass_Data_Schema_v1.0.pdf` — approved ERD and data dictionary (27 operational tables / 275 columns).
- `docs/reference/Care_Compass_User_Stories.xlsx` — user stories.
- `docs/reference/Care_Compass_Enterprise_Ontology.docx` — enterprise ontology.
- `server/sql/001_care_compass_schema.sql` — PostgreSQL DDL and FK constraints.
- `server/sql/schema-manifest.json` — table, column, primary-key and row-count manifest.

## Requirements
- Node.js 20+
- PostgreSQL 15+
- Windows PowerShell, macOS Terminal or Linux shell

## 1. Run the UI locally
From this folder:
```bash
npm install
cp .env.example .env
```
Configure the root `.env` for your machine before starting Vite. In particular, set `FRONTEND_HOST`, `FRONTEND_PORT`, `BACKEND_HOST`, and `BACKEND_PORT`; Vite reads these values during startup. Then run:
```bash
npm run dev
```
Open the configured frontend URL (`FRONTEND_HOST` and `FRONTEND_PORT`).

The React application loads the PostgreSQL API URL from `VITE_API_URL`. When it is blank, it follows `BACKEND_HOST` and `BACKEND_PORT`. The dashboard and operational controls use the configured API; if it is unavailable, the UI falls back to the bundled local preview and reports local mode.

## 2. Create the database
All runtimes use the single root `.env` file created in step 1. Set `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER` and `DB_PASSWORD`. The backend and Node service build the connection URL from these values. `DATABASE_URL` may be set to a full URL instead, but when `CARECOMPASS_LOCAL_DATABASE_ONLY=true` its host, port, database, username and password must match the individual `DB_*` values.

On Windows, `npm run local` initializes the isolated PostgreSQL cluster, applies the schema, and imports the synthetic workbook once. For a manually managed database, run the schema with the `psql` command using values from the root `.env`:
```bash
psql -h <DB_HOST> -p <DB_PORT> -U <DB_USER> -d <DB_NAME> -f server/sql/001_care_compass_schema.sql
```
For hosted PostgreSQL, use the provider's connection string and required SSL settings.

## 3. Import all synthetic workbook records
From the repository root:
```bash
npm --prefix server run db:import
```
This imports the 27 operational sheets. The five guidance/metadata sheets (`START_HERE`, `relationship_map`, `QA_validation`, `data_dictionary`, `Golden_scenarios`) are reference material and are not operational tables.
To empty the operational tables before reimporting:
```bash
node server/scripts/import-workbook.js server/data/Care_Compass_Synthetic_Data.xlsx --replace
```
Only run `--replace` against a development/test database: it truncates the operational tables.

## 4. Start the API
From the repository root:
```bash
npm --prefix server run dev
```
Health check and routes are served at `http://<NODE_HOST>:<NODE_PORT>/api/...`.
The Express service is an authenticated gateway only: it forwards every `/api` request to FastAPI (`BACKEND_HOST`/`BACKEND_PORT`) with only the `Authorization`, `Accept` and `Content-Type` headers, and has no database access of its own. FastAPI enforces sessions and role permissions from `shared/access-policy.json`; deploy `shared/` alongside `backend/`.
Validate all five scenarios after import with `npm --prefix server run validate:scenarios`.

## 5. Deployment outline
- Frontend: deploy the root Vite project to Vercel; build command `npm run build`, output directory `dist`; set the `VITE_*` values required for the browser.
- API: deploy `backend/` (FastAPI) together with `shared/access-policy.json`. Optionally deploy `server/` as a Node gateway; start command `npm start`; configure `NODE_HOST`, `NODE_PORT`, `BACKEND_HOST`, `BACKEND_PORT`, and `CORS_ORIGINS` (the gateway needs no `DB_*` values; only the importer/validator scripts do). Set `CARECOMPASS_LOCAL_DATABASE_ONLY=false` only for an intentional remote deployment.
- Database: provision managed PostgreSQL, execute the SQL migration once, then run the importer from a secure environment.
- Do not commit `.env` files or production credentials.

## Important fidelity and safety notes
- IDs remain strings; do not cast them to numbers or regenerate them.
- `scenario_id` is descriptive metadata, not an FK to a database scenario table.
- `audit_log.entity_id` is polymorphic and intentionally has no ordinary FK.
- `inventory.available_qty` must equal `on_hand_qty - reserved_qty`.
- Hospital-wide shipments may have no patient allocation; patient linkage is through `shipment_patient_allocation`.
- Lifecycle history remains in `shipment_events` and `ticket_status_history`; do not overwrite it with only a current status.
- Synthetic coordinates are approximate and are not navigation-grade.
- This dataset is fictional. Never upload real patient data to a public demo.

## Golden scenario engine
- `GET /api/scenarios` lists SCN1–SCN5.
- `GET /api/scenarios/:id` returns the linked source records for the requested scenario.
- `POST /api/scenarios/:id/execute` runs an idempotent PostgreSQL transaction, applies missing target-state updates, checks the linked records and returns step-level results.
- The Executive Twin includes a Golden Scenario Runner for all five scenarios.
- Run `npm run validate:scenarios` from `server/` after import to validate all five traces directly against the database.

The source workbook already contains completed synthetic scenario traces. The scenario engine verifies and restores expected final state when a linked target field is incomplete; it does not invent new source entities or change the scenario definitions. It also reports source-data mismatches instead of silently rewriting them (the SCN1 supply item labels and SCN4 recall/device manufacturer-model labels currently differ in the supplied workbook).

## What is and is not complete in this handoff
Included: existing six-module React UI, PostgreSQL data hydration, allowlisted persistent UI actions, audit writes, five scenario transaction endpoints, scenario step checks, full 32-sheet synthetic workbook, schema DDL for 27 operational tables, workbook importer, validation script and source reference documents.

Still required before production: production authentication and server-enforced RBAC, live GIS routing, real EHR/device integrations, automated browser end-to-end tests, and execution/validation against your own hosted PostgreSQL environment. The rule-based Copilot is not an LLM service. This is a development handoff, not a certified clinical or production system.
