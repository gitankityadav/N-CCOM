"""Administrator workspace. Shows system state, never patient details, secrets or password hashes."""
from __future__ import annotations

import secrets
import time

from fastapi import APIRouter, HTTPException, Request
from psycopg.rows import dict_row

from app.auth import account_store, get_actor
from app.command import ai, routing, weather
from app.command.api import C, Ctx
from app.command.core import audit, role_of, rows, scalar
from app.command.demo import ensure_demo_window
from app.config import get_settings
from app.database import get_db_pool
from app.demo_accounts import DemoAccountError, hasher
from app.permissions import load_policy, require_capability

router = APIRouter(prefix="/api/command/admin", tags=["Administration"])
STARTED = time.time()


def _admin(c: Ctx) -> None:
    require_capability(c.actor, "admin_console", "Administrator access is required.")


@router.get("/health")
def health(c: Ctx = C):
    _admin(c)
    s, t0 = get_settings(), time.perf_counter()
    scalar(c.cur, "SELECT 1")
    ping = round((time.perf_counter() - t0) * 1000, 1)
    st = get_db_pool().get_stats()
    steps = {r["status"]: r["n"] for r in rows(c.cur, "SELECT status,count(*) n FROM cc_agent_steps WHERE kind='agent' AND started_at>NOW()-INTERVAL '24 hours' GROUP BY 1")}
    runs = {r["status"]: r["n"] for r in rows(c.cur, "SELECT status,count(*) n FROM cc_workflow_runs GROUP BY 1")}
    calls = rows(c.cur, "SELECT status,error_code,count(*) n,sum(input_tokens) tin,sum(output_tokens) tout,round(avg(latency_ms))::int ms FROM cc_model_calls WHERE created_at>NOW()-INTERVAL '7 days' GROUP BY 1,2 ORDER BY 3 DESC")
    return {"api": {"status": "running", "uptime_s": round(time.time() - STARTED), "environment": s.node_env, "bind": f"{s.backend_host}:{s.backend_port}"},
            "database": {"status": "connected", "latency_ms": ping, "version": scalar(c.cur, "SHOW server_version"), "size": scalar(c.cur, "SELECT pg_size_pretty(pg_database_size(current_database()))"), "local_only": s.carecompass_local_database_only, "pool_size": st.get("pool_size"), "pool_available": st.get("pool_available"), "waiting": st.get("requests_waiting"),
                         "migrations": rows(c.cur, "SELECT version,applied_at FROM cc_schema_migrations ORDER BY version") if scalar(c.cur, "SELECT to_regclass('public.cc_schema_migrations') IS NOT NULL") else []},
            "ai": ai.status(), "model_calls": calls, "agent_steps_24h": steps, "workflows": runs,
            "integrations": [{"name": "Weather (Open-Meteo)", "status": "enabled" if s.carecompass_weather_provider == "open-meteo" else "disabled", "note": f"Public service, no key. Last state: {weather.status()['state']}. Demonstration presets work without it."},
                             {"name": f"Road routing ({'OSRM' if s.carecompass_routing_provider == 'osrm' else 'offline estimate'})", "status": "enabled" if s.carecompass_routing_provider == "osrm" else "disabled",
                              "note": f"Last state: {routing.status()['state']}. Sends only hub and city-centre coordinates. Falls back to labelled straight-line estimates." if s.carecompass_routing_provider == "osrm" else "CARECOMPASS_ROUTING_PROVIDER=estimate: distances are straight line x 1.25 and labelled as estimates."},
                             {"name": "Map tiles (OpenStreetMap)", "status": "browser", "note": "Loaded by the browser. The region map still shows markers without tiles."},
                             {"name": "Automation scheduler", "status": "enabled" if s.carecompass_enable_automation_scheduler else "disabled", "note": "CARECOMPASS_ENABLE_AUTOMATION_SCHEDULER"},
                             {"name": "EHR and device telemetry", "status": "not connected", "note": "No live clinical system is integrated."}],
            "counts": {t: scalar(c.cur, f"SELECT count(*) FROM {t}") for t in ("hospitals", "patients", "nurses", "medical_devices", "logistics_shipments", "service_tickets", "audit_log")}}


@router.get("/ai-usage")
def ai_usage(c: Ctx = C, days: int = 7):
    """Token use, estimated cost, cache hits and fallback frequency per agent. No prompts or answers are stored."""
    _admin(c)
    return ai.usage_summary(c.cur, max(1, min(days, 90)))


@router.post("/ai-check")
def ai_check(request: Request):
    actor = get_actor(request)
    require_capability(actor, "admin_console", "Administrator access is required.")
    result = ai.health_check()
    with get_db_pool().connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        audit(cur, actor, "ai_provider", result["provider"], "AI_CONNECTION_TESTED", {}, {"check": result["check"], "error": result.get("error_code")})
    return result


@router.get("/errors")
def errors(c: Ctx = C):
    _admin(c)
    return {"workflows": rows(c.cur, "SELECT run_id,title,error,updated_at FROM cc_workflow_runs WHERE status='failed' ORDER BY updated_at DESC LIMIT 25"),
            "model": rows(c.cur, "SELECT agent_id,error_code,latency_ms,created_at FROM cc_model_calls WHERE status='error' ORDER BY created_at DESC LIMIT 25"),
            "sign_in": rows(c.cur, "SELECT performed_by,event_datetime_utc FROM audit_log WHERE action='SIGN_IN_FAILED' ORDER BY event_datetime_utc DESC LIMIT 25")}


@router.get("/runs")
def runs(c: Ctx = C):
    _admin(c)
    return {"rows": rows(c.cur, "SELECT s.step_id,s.agent_id,s.title,s.kind,s.status,s.started_at,s.duration_ms,s.error,s.run_id,s.requested_role,w.title run_title,s.reasoning->>'status' ai,s.reasoning->>'error_code' ai_error FROM cc_agent_steps s LEFT JOIN cc_workflow_runs w USING (run_id) ORDER BY s.step_id DESC LIMIT 150")}


@router.get("/security")
def security(c: Ctx = C):
    _admin(c)
    s, pol = get_settings(), load_policy()
    local = s.backend_host in ("127.0.0.1", "localhost", "::1")
    role = scalar(c.cur, "SELECT rolsuper OR rolcreaterole OR rolcreatedb FROM pg_roles WHERE rolname=current_user")
    checks = [("API listens on this computer only", local, f"{s.backend_host}:{s.backend_port}"), ("Database is on this computer", s.is_configured_local_database, f"{s.db_host}:{s.db_port}"),
              ("Database account has no administrator rights", not role, s.db_user), ("Session secret is long enough", len(s.carecompass_session_secret) >= 32, "At least 32 characters"),
              ("Browser access is limited to listed origins", "*" not in s.allowed_origins, ", ".join(s.allowed_origins)), ("Demonstration accounts are off in production", s.node_env.lower() != "production" or not account_store().enabled, s.node_env),
              ("Sessions expire within a working day", s.carecompass_session_hours <= 12, f"{s.carecompass_session_hours} hours"), ("Database traffic is encrypted or local", s.pgsslmode != "disable" or s.is_configured_local_database, f"PGSSLMODE={s.pgsslmode}")]
    return {"checks": [{"label": a, "ok": bool(b), "detail": d} for a, b, d in checks],
            "roles": [{"role": r, "persona": p["label"], "scope": p["scope"], "screens": len(pol["screens"][r]), "agents": len(pol["agents"][r]), "gates": [g for g, x in pol["approval_gates"].items() if r in x]} for r, p in pol["personas"].items()],
            "sign_ins": rows(c.cur, "SELECT action,performed_by,event_datetime_utc FROM audit_log WHERE entity_type='session' ORDER BY event_datetime_utc DESC LIMIT 30"),
            "remaining": ["Local accounts have no multi-factor sign-in or single sign-on", "Sign-in throttling is held in memory by one API process", "The session token is kept in browser storage, so script injection would expose it", "Audit records are append-only by application design, not by database permission"]}


@router.get("/users")
def users(c: Ctx = C):
    _admin(c)
    last = {r["entity_id"]: r["at"] for r in rows(c.cur, "SELECT entity_id,max(event_datetime_utc) at FROM audit_log WHERE action='SIGNED_IN' GROUP BY 1")}
    label = {r: p["label"] for r, p in load_policy()["personas"].items()}
    return {"rows": [{"login": a.logins[-1], "logins": a.logins, "name": a.profile["name"], "role": a.profile["role"], "persona": label.get(a.profile["role"], a.profile["role"]), "scope_id": a.profile.get("nurseId") or a.profile.get("hospitalId") or a.profile.get("employeeId"), "disabled": a.disabled, "last_sign_in": max((last[x] for x in a.logins if x in last), default=None)} for a in account_store().accounts()]}


@router.post("/users/{login}/{action}")
def change_user(login: str, action: str, c: Ctx = C):
    _admin(c)
    if action not in ("enable", "disable", "reset-password"):
        raise HTTPException(404, {"error": "Unknown action."})
    if login == c.actor.get("email") and action == "disable":
        raise HTTPException(409, {"error": "You cannot disable the account you are using."})
    temporary = None
    try:
        if action == "reset-password":
            temporary = f"Cc-{secrets.token_urlsafe(12)}"
            account_store().replace(login, password_hash=hasher.hash(temporary))
        else:
            account_store().replace(login, disabled=action == "disable")
    except DemoAccountError as exc:
        raise HTTPException(404, {"error": str(exc)}) from None
    audit(c.cur, c.actor, "account", login, f"ACCOUNT_{action.upper().replace('-', '_')}")
    return {"status": "saved", **({"temporary_password": temporary} if temporary else {})}


@router.post("/demo-window")
def demo_window(c: Ctx = C):
    require_capability(c.actor, "demo_window_refresh", "Administrator access is required.")
    s = get_settings()
    if s.node_env.lower() == "production" or not s.is_configured_local_database:
        raise HTTPException(409, {"error": "Demonstration records can be added only to the local database."})
    return ensure_demo_window(c.cur, c.actor, force=True)
