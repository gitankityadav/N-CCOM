# Database migration guide

`npm run local` creates the schema, loads the dataset once and applies new migrations. You need this page only for other databases.

## A new database

```powershell
psql -h HOST -p PORT -U USER -d DATABASE -v ON_ERROR_STOP=1 -f server/sql/001_care_compass_schema.sql
npm --prefix server run db:import
psql -h HOST -p PORT -U USER -d DATABASE -v ON_ERROR_STOP=1 -f server/sql/003_normalize_icu_capacity.sql
cd backend
.venv\Scripts\python.exe scripts\migrate.py
```

`002_patient_acuity_audit.sql` in `server/sql` is a read-only check, not a migration.

## An existing Care Compass database

1. Back it up: `pg_dump -Fc -f before.dump …`.
2. Set `DB_*` in `.env`.
3. Run `scripts\migrate.py --status`, then `scripts\migrate.py`.

Migration 002 adds tables and relaxes three columns. It changes no existing row. It was tested on databases created from the supplied dataset, not on a copy of your cloud database.

## Undo

`backend/migrations/002_command_platform.down.sql` removes the added tables **and all workflow, approval and handover history in them**. Back up first. It cannot restore the three required columns while open work orders exist.

## Add a migration

Create `003_name.up.sql` and `003_name.down.sql` in `backend/migrations`. Files run once, in name order, each in a transaction.
