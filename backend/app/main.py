import asyncio
import logging
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import get_settings
from app.diagnostics import log_stage
from app.database import get_db_pool
from app.auth import account_store, authenticate, get_actor, issue_token, revoke_session
from app.permissions import load_policy
from app.routes.data import router as data_router
from app.routes.mutations import router as mutations_router
from app.routes.scenarios import router as scenarios_router
from app.routes.automation import automation_scheduler, router as automation_router
from app.routes.h6_agent import router as h6_agent_router
from app.routes.sarah_agents import router as sarah_agents_router
from app.routes.sarah_copilot import router as sarah_copilot_router
from app.h1.api import router as h1_router
from app.command.admin import router as admin_router
from app.command.api import router as command_router
from app.command.sarah import router as sarah_router
from app.command.core import audit
from app.command.startup import prepare
from app.security import HardeningMiddleware, throttle

settings = get_settings()
# Fail fast if the shared role policy is missing or would allow an H6 bypass.
load_policy()
log = logging.getLogger("care_compass.api")
# Fail fast on an unsafe demo-account setup (for example demo accounts requested in production).
log.info("Demo sign-in: %s", account_store().check_configuration())
pool = get_db_pool()
h6_diagnostic_log = logging.getLogger("care_compass.h6.diagnostics")


@asynccontextmanager
async def lifespan(app: FastAPI):
    pool.open()
    await asyncio.to_thread(prepare)
    task = None
    if settings.carecompass_enable_automation_scheduler:
        if not settings.carecompass_local_database_only or not settings.is_configured_local_database:
            pool.close()
            raise RuntimeError("Automation scheduler requires the configured isolated local database.")
        task = asyncio.create_task(automation_scheduler())
    try:
        yield
    finally:
        if task is not None:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        pool.close()


app = FastAPI(
    title="Care Compass API",
    description="Healthcare GIS Command Center API",
    version="2.0.0",
    lifespan=lifespan,
    # Interactive API docs are a development aid only.
    **({"docs_url": None, "redoc_url": None, "openapi_url": None} if settings.node_env.lower() == "production" else {}),
)


@app.middleware("http")
async def h6_request_diagnostics(request, call_next):
    """Start H6 correlation before route authentication or validation can reject it."""
    if request.method != "POST" or request.url.path != "/api/h6/explain":
        return await call_next(request)

    request_id = uuid.uuid4().hex
    request_started = time.perf_counter()
    request.state.h6_diagnostic_request_id = request_id
    request.state.h6_diagnostic_started_at = request_started
    log_stage(h6_diagnostic_log, request_id, "request_entry", "start")

    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    if response.status_code in {401, 403}:
        log_stage(
            h6_diagnostic_log,
            request_id,
            "authentication_rejection",
            "end",
            started_at=request_started,
            http_status=response.status_code,
            error_category="authorization",
            error_code=f"http_{response.status_code}",
        )
    return response


@app.exception_handler(Exception)
async def unhandled_exception_handler(_request, exc: Exception):
    log.error("Unhandled API exception: %s", type(exc).__name__)
    return JSONResponse(
        status_code=500,
        content={"detail": {"error": "The service could not complete the request."}},
    )

# Added before CORS, so CORS stays outermost and a browser can read refusals from this layer.
app.add_middleware(HardeningMiddleware, max_body=settings.carecompass_max_body_bytes)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Accept"],
    expose_headers=["Server-Timing"],
)

app.include_router(command_router)
app.include_router(sarah_router)
app.include_router(admin_router)
app.include_router(data_router)
app.include_router(mutations_router)
app.include_router(scenarios_router)
app.include_router(automation_router)
app.include_router(h6_agent_router)
app.include_router(sarah_agents_router)
app.include_router(sarah_copilot_router)
app.include_router(h1_router)


LOGIN_FAILED = "Employee ID/email or password is incorrect."


def _auth_audit(who: str, action: str, detail: dict) -> None:
    """Sign-in events belong in the audit trail, but a logging failure must not block sign-in."""
    try:
        with pool.connection() as connection, connection.cursor() as cursor:
            audit(cursor, who, "session", detail.get("login", "")[:64] or "unknown", action, {}, detail)
    except Exception as exc:
        log.warning("Sign-in event was not recorded: %s", type(exc).__name__)


LOOPBACK = {"127.0.0.1", "::1", "localhost", "testclient"}
FORWARDED = ("cf-connecting-ip", "x-forwarded-for", "forwarded", "x-real-ip")


def caller_address(request: Request) -> str:
    """The caller's address for throttling and audit.

    The website's own server proxies /api from this computer, so behind it every request comes from 127.0.0.1.
    Forwarded-address headers are trusted only then; a caller reaching the API directly cannot set its own address.
    """
    peer = request.client.host if request.client else "unknown"
    if peer not in LOOPBACK:
        return peer
    cf = request.headers.get("cf-connecting-ip", "").strip()
    if cf:
        return cf[:64]
    xff = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    return xff[:64] or peer


@app.post("/api/auth/login")
def login(request: Request, body: dict = Body(...)):
    store = account_store()
    if store.enabled and not store.available():
        log.warning("Sign-in attempted but the demo account file is missing.")
        raise HTTPException(status_code=503, detail="Sign-in is not available on this server.")
    login_id = str(body.get("login", "")).strip().lower()[:254]
    address = caller_address(request)
    throttle.check(login_id, address)
    profile = authenticate(login_id, body.get("password"))
    if profile is None:
        throttle.failed(login_id, address)
        # Record only logins that exist, so a password typed into the wrong box is never stored.
        known = store.available() and any(login_id in a.logins for a in store.accounts())
        _auth_audit(login_id if known else "Unknown login", "SIGN_IN_FAILED", {"login": login_id if known else ""})
        raise HTTPException(status_code=401, detail=LOGIN_FAILED)
    throttle.succeeded(login_id)
    user = {**profile, "email": login_id}
    _auth_audit(f"{profile['name']} ({profile.get('employeeId') or profile.get('nurseId') or login_id}) · {profile['role']}", "SIGNED_IN", {"login": login_id})
    return {"access_token": issue_token(user), "user": user}


@app.post("/api/auth/logout")
def logout(request: Request):
    """Revoke this session on the server so the token cannot be reused."""
    actor = get_actor(request)
    if actor.get("jti"):
        with pool.connection() as connection, connection.cursor() as cursor:
            cursor.execute("INSERT INTO cc_revoked_sessions(jti,expires_at) VALUES (%s,to_timestamp(%s)) ON CONFLICT DO NOTHING", (actor["jti"], actor["exp"]))
            audit(cursor, actor, "session", actor.get("email", "")[:64], "SIGNED_OUT")
        revoke_session(actor["jti"], actor["exp"])
    return {"status": "signed_out"}


@app.get("/")
def root():
    return {
        "service": "Care Compass API",
        "status": "running",
    }


@app.get("/api/health")
def health():
    try:
        with pool.connection() as connection:
            connection.execute("SELECT 1")

        return {
            "status": "ok",
            "database": "connected",
            "service": "Care Compass API",
        }

    except Exception:
        raise HTTPException(
            status_code=503,
            detail={
                "status": "error",
                "message": "Database unavailable",
            },
        )


@app.get("/api/agent-health")
def agent_health():
    return health()



@app.get("/api/health/integrations")
def integrations(request: Request, probe_gemini: bool = False):
    """Readiness of each part, for "npm run local:check" on this computer only. States, never secrets or records.

    Each part reports configured (settings present), reachable (a real request answered) and operational.
    Weather and routing make one small real request each. Gemini is called only with probe_gemini=true,
    because that request uses tokens.
    """
    # A request that came through the website's proxy or a tunnel carries forwarding headers: not this computer.
    local = (request.client.host if request.client else "") in LOOPBACK and not any(h in request.headers for h in FORWARDED)
    if not local:
        raise HTTPException(status_code=404, detail="Not found")
    from pathlib import Path
    from app.command import ai, routing, weather
    from app.command.agents import AGENTS
    from app.command.workflows import DEFINITIONS
    out = {}
    try:
        with pool.connection() as connection:
            applied = {r[0] for r in connection.execute("SELECT version FROM cc_schema_migrations").fetchall()}
            running = connection.execute("SELECT count(*) FROM cc_workflow_runs WHERE status='running'").fetchone()[0]
        files = {f.name.removesuffix(".up.sql") for f in (Path(__file__).resolve().parents[1] / "migrations").glob("*.up.sql")}
        out["database"] = {"operational": not (files - applied), "migrations_applied": len(files & applied), "migrations_pending": sorted(files - applied)}
        out["orchestrator"] = {"operational": True, "workflows": len(DEFINITIONS), "runs_in_progress": running}
    except Exception:
        out["database"] = {"operational": False}
        out["orchestrator"] = {"operational": False}
    out["agents"] = {"total": len(AGENTS), "hybrid": sum(a.reasoning for a in AGENTS.values()), "deterministic": sum(not a.reasoning for a in AGENTS.values())}
    g = ai.status()
    out["gemini"] = {"configured": ai.configured(), "state": g["state"], "provider": g["provider"], "model": g["model"],
                     "light_model": ai.model_for("light") or None, "missing": g["missing"]}
    if probe_gemini and ai.configured():
        check = ai.health_check()
        out["gemini"].update(reachable=check["check"] == "available", error_code=check.get("error_code"), latency_ms=check.get("latency_ms"))
    out["weather"] = weather.probe()
    out["routing"] = routing.probe() if settings.carecompass_routing_provider == "osrm" else routing.status()
    return out
