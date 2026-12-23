"""Apply pending SQL migrations in order. Safe to run repeatedly.

    python scripts/migrate.py            apply pending migrations
    python scripts/migrate.py --status   list them without changing anything
"""
import sys
from pathlib import Path

import psycopg

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
from app.config import get_settings  # noqa: E402


def main() -> int:
    s = get_settings()
    files = sorted((BACKEND / "migrations").glob("*.up.sql"))
    with psycopg.connect(s.database_url, sslmode=s.pgsslmode) as conn:
        conn.execute("SELECT pg_advisory_lock(740035)")
        conn.execute("CREATE TABLE IF NOT EXISTS public.cc_schema_migrations (version TEXT PRIMARY KEY, applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW())")
        conn.commit()
        done = {r[0] for r in conn.execute("SELECT version FROM public.cc_schema_migrations")}
        for f in files:
            version = f.name.removesuffix(".up.sql")
            if version in done:
                print(f"applied   {version}")
            elif "--status" in sys.argv:
                print(f"PENDING   {version}")
            else:
                conn.execute(f.read_text(encoding="utf-8"))
                conn.execute("INSERT INTO public.cc_schema_migrations(version) VALUES (%s)", (version,))
                conn.commit()  # each file and its version row commit together
                print(f"migrated  {version}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
