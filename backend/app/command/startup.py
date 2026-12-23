"""Startup checks for the command platform. Schema changes belong to scripts/migrate.py, never to the API."""
import logging

from psycopg.rows import dict_row

from app.auth import revoke_session
from app.command.demo import ensure_demo_window
from app.command.workflows import recover_interrupted
from app.config import get_settings
from app.database import get_db_pool

log = logging.getLogger("care_compass.startup")


def prepare() -> None:
    try:
        with get_db_pool().connection() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute("SELECT to_regclass('public.cc_workflow_runs') IS NOT NULL AS ok")
            if not cur.fetchone()["ok"]:
                log.error("The command platform schema is missing. Run: python scripts/migrate.py")
                return
            cur.execute("DELETE FROM cc_revoked_sessions WHERE expires_at<NOW()")
            cur.execute("SELECT jti,EXTRACT(EPOCH FROM expires_at)::float AS exp FROM cc_revoked_sessions")
            for r in cur.fetchall():
                revoke_session(r["jti"], r["exp"])
            s = get_settings()
            if s.node_env.lower() != "production" and s.is_configured_local_database:
                ensure_demo_window(cur)
        n = recover_interrupted()
        if n:
            log.warning("%s workflow(s) were interrupted by the last shutdown and marked as failed.", n)
    except Exception as exc:
        log.error("Command platform startup checks failed: %s", type(exc).__name__)
