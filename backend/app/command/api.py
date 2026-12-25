"""HTTP API for the unified command platform. Every route authenticates, checks role and applies record scope."""
from __future__ import annotations

import csv
import io
import time
from datetime import timedelta
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from psycopg.rows import dict_row
from pydantic import BaseModel, ConfigDict, Field

from app.auth import get_actor
from app.command import agents as ag, ai, gaps as gp, routing, weather, workflows as wf
from app.command.agents import AGENTS, EVIDENCE_ITEMS, Params, failure_risk
from app.command.core import (
    CITY, HOME_HOSPITAL, NON_CLOSED_TICKET, OPEN_SHIPMENT, UNIT_FLOOR, ZONES, assert_hospital, assert_patient, audit, campus_metres, city_point, device, devices, home_zone,
    new_id, notify, one, patient_filter, person, require_action, require_screen, road_estimate, role_of, routes, rows, scalar, scope_hospital, sees_names, sla,
    technician_options, utcnow, zone_label, zone_point,
)
from app.database import get_db_pool
from app.permissions import actor_label, load_policy, require_capability

router = APIRouter(prefix="/api/command", tags=["Command platform"])
Id = r"^[A-Z0-9-]{3,40}$"


class Ctx:
    """Authenticated actor plus one transaction. Commits when the route returns, rolls back on any error."""
    def __init__(self, actor, cur):
        self.actor, self.cur, self.role = actor, cur, role_of(actor)
        self._h = ...

    @property
    def hospital(self) -> str | None:
        if self._h is ...:
            self._h = scope_hospital(self.cur, self.actor)
        return self._h


def ctx(request: Request):
    actor = get_actor(request)
    require_capability(actor, "command_center", "Your role does not have access to the command platform.")
    with get_db_pool().connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        yield Ctx(actor, cur)


# function scope: commit before the response is sent, so a client never reads its own write too early
C = Depends(ctx, scope="function")


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


def kpi(label, value, note, tone="blue", screen=None):
    return {"label": label, "value": value, "note": note, "tone": tone, "screen": screen}


def part(label, value, tone):
    return {"label": label, "value": value, "tone": tone}


def need(title, note, tone, screen, action="Open", **extra):
    return {"title": title, "note": note, "tone": tone, "screen": screen, "action": action, **extra}


# ------------------------------------------------------------------ session and shell
@router.get("/me")
def me(c: Ctx = C):
    pol = load_policy()
    p = pol["personas"][c.role]
    h = one(c.cur, "SELECT hospital_id,hospital_name,city,state FROM hospitals WHERE hospital_id=%s", (c.hospital or "HOSP0034",))
    return {"name": c.actor.get("name"), "role": c.role, "persona": p["label"], "home": p["home"], "screens": pol["screens"][c.role], "agents": pol["agents"][c.role],
            "scope": p["scope"], "hospital": h, "network": c.hospital is None, "names": sees_names(c.actor),
            "start": [w for w, r in pol["workflow_start"].items() if c.role in r], "actions": [a for a, r in pol["actions"].items() if c.role in r],
            "gates": [g for g, r in pol["approval_gates"].items() if c.role in r], "expires_at": c.actor.get("exp"), "ai": ai.status()["state"]}


def _inbox_where(c: Ctx) -> tuple[str, list]:
    if c.role == "Nurse":
        return "role='Nurse' AND nurse_id=%s", [c.actor["nurseId"]]
    return "role=%s AND (%s::text IS NULL OR hospital_id IS NULL OR hospital_id=%s)", [c.role, c.hospital, c.hospital]


@router.get("/pulse")
def pulse(c: Ctx = C):
    w, p = _inbox_where(c)
    return {"decisions": len(_approvals(c)), "unread": scalar(c.cur, f"SELECT count(*) FROM cc_notifications WHERE read_at IS NULL AND {w}", p)}


@router.get("/notifications")
def notifications(c: Ctx = C):
    w, p = _inbox_where(c)
    return {"rows": rows(c.cur, f"SELECT notification_id,severity,title,body,screen,run_id,read_at,created_at FROM cc_notifications WHERE {w} ORDER BY created_at DESC LIMIT 60", p)}


@router.post("/notifications/read")
def read_notifications(c: Ctx = C):
    w, p = _inbox_where(c)
    c.cur.execute(f"UPDATE cc_notifications SET read_at=NOW(),read_by=%s WHERE read_at IS NULL AND {w}", [actor_label(c.actor), *p])
    return {"updated": c.cur.rowcount}


# ------------------------------------------------------------------ workflows and approvals
# Roles without a care or biomedical need see the outcome of care steps, not the patient evidence behind them.
CARE_STEPS = {"H1", "H2", "H3", "H4", "H6"}
LIMITED = {"Vendor Service Manager", "Logistics Manager", "Healthcare Command Lead", "Administrator"}


def _approvals(c: Ctx, limit: int = 50) -> list[dict]:
    gates = [g for g, r in load_policy()["approval_gates"].items() if c.role in r]
    where, params = ("a.patient_id IN (SELECT patient_id FROM nurse_patient_assignment WHERE nurse_id=%s AND active_status)", [c.actor["nurseId"]]) if c.role == "Nurse" else ("(%s::text IS NULL OR a.hospital_id=%s)", [c.hospital, c.hospital])
    return rows(c.cur, f"SELECT a.*,w.title run_title,w.workflow FROM cc_approvals a JOIN cc_workflow_runs w USING (run_id) WHERE a.status='pending' AND a.gate=ANY(%s) AND {where} ORDER BY a.requested_at LIMIT %s", [gates, *params, limit])


def _limit_run(c: Ctx, d: dict) -> dict:
    if c.role in LIMITED:
        for s in d["timeline"]:
            if s["agent_id"] in CARE_STEPS and s.get("output"):
                s["output"] = {"summary": s["output"]["summary"], "restricted": True}
                s["reasoning"] = None
        for a in d["approvals"]:
            if c.role not in a["roles"]:
                a["proposal"] = {"summary": a["proposal"].get("summary", ""), "fields": [], "restricted": True}
    if c.role == "Vendor Service Manager":
        d["patient_id"] = None
    return d


def _run_scope(c: Ctx) -> tuple[str, list]:
    where, params = wf.run_filter(c.cur, c.actor)
    if c.role == "Vendor Service Manager":
        where += " AND w.workflow LIKE 'DEVICE_%%'"
    return where, params


@router.get("/workflows")
def list_workflows(c: Ctx = C, status: Literal["running", "awaiting_approval", "completed", "failed", "rejected"] | None = None):
    where, params = _run_scope(c)
    return {"rows": rows(c.cur, f"""SELECT w.run_id,w.workflow,w.title,w.status,w.started_by,w.started_role,w.created_at,w.updated_at,w.error,
        (SELECT title FROM cc_agent_steps s WHERE s.run_id=w.run_id ORDER BY step_id DESC LIMIT 1) step,w.position FROM cc_workflow_runs w WHERE {where} AND (%s::text IS NULL OR w.status=%s) ORDER BY w.created_at DESC LIMIT 100""", [*params, status, status]),
            "names": wf.NAMES, "sizes": {k: len(v) for k, v in wf.DEFINITIONS.items()}}


@router.get("/workflows/{run_id}")
def get_workflow(run_id: str, c: Ctx = C):
    d = wf.detail(c.cur, c.actor, run_id)
    if c.role == "Vendor Service Manager" and not d["workflow"].startswith("DEVICE_"):
        raise HTTPException(404, {"error": "Workflow not found in your scope."})
    return _limit_run(c, d)


class StartBody(Body):
    device_id: str | None = Field(None, pattern=r"^DEV\d{6}$")
    failure_type: Literal["Battery degradation", "Connectivity loss", "Temperature threshold", "Performance degradation", "Does not power on"] = "Performance degradation"
    severity: Literal["Critical", "High", "Medium"] = "High"
    description: str = Field("", max_length=500)
    recall_case_id: str | None = Field(None, pattern=Id)
    hospital_id: str | None = Field(None, pattern=r"^HOSP\d{4}$")
    preset: Literal["clear", "rain", "storm", "ice", "heat", "fog"] | None = None
    session_id: str | None = Field(None, pattern=Id)
    patient_id: str | None = Field(None, pattern=r"^PAT\d{6}$")
    device_type: Literal["Infusion Pump", "Patient Monitor", "Ventilator", "Defibrillator", "Ultrasound"] = "Infusion Pump"
    unit: Literal["ICU", "Cardiology", "Med-Surg", "OR", "Radiology", "ED"] = "ICU"


@router.post("/workflows/{workflow}/start", status_code=201)
def start_workflow(workflow: str, body: StartBody, request: Request):
    actor = get_actor(request)
    require_capability(actor, "command_center", "Your role does not have access to the command platform.")
    with get_db_pool().connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        run_id = wf.start(cur, actor, workflow, body.model_dump(exclude_none=True))
    wf.submit(run_id)
    return {"run_id": run_id}


@router.get("/approvals")
def approvals(c: Ctx = C):
    return {"rows": _approvals(c)}


class DecisionBody(Body):
    approve: bool
    checklist_confirmed: bool = False
    choice: dict[str, str] = Field(default_factory=dict, max_length=10)
    note: str = Field("", max_length=500)


@router.post("/approvals/{approval_id}/decide")
def decide(approval_id: str, body: DecisionBody, request: Request):
    actor = get_actor(request)
    require_capability(actor, "command_center", "Your role does not have access to the command platform.")
    with get_db_pool().connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        run_id = wf.decide(cur, actor, approval_id, body.approve, body.choice, body.note, body.checklist_confirmed)
    if body.approve:
        wf.submit(run_id, actor)
    return {"run_id": run_id, "status": "approved" if body.approve else "rejected"}


# ------------------------------------------------------------------ agents
@router.get("/agents")
def list_agents(c: Ctx = C):
    pol = load_policy()
    use = {r["agent_id"]: r for r in rows(c.cur, "SELECT agent_id,count(*) runs,count(*) FILTER (WHERE status='failed') failed,max(started_at) last_at,round(avg(duration_ms))::int avg_ms FROM cc_agent_steps WHERE kind='agent' GROUP BY 1")}
    label = {r: p["label"] for r, p in pol["personas"].items()}
    state = ai.status()
    return {"ai": state, "rows": [{"id": a.id, "name": a.name, "domain": a.domain, "kind": a.kind, "responsibility": a.responsibility, "inputs": a.inputs, "required": ag.REQUIRED.get(a.id), "tables": a.tables, "boundary": a.boundary,
        "reasoning": a.reasoning, "tier": a.tier if a.reasoning else None, "model": ai.model_for(a.tier) or None if a.reasoning else None, "brief": a.brief, "uses": a.uses, "mine": a.id in pol["agents"][c.role], "personas": [label[r] for r, x in pol["agents"].items() if a.id in x], **{k: use.get(a.id, {}).get(k) for k in ("runs", "failed", "last_at", "avg_ms")},
        "mode": "rules" if not a.reasoning else "rules + Gemini" if state["state"] != "not_configured" else "degraded: rules only"} for a in AGENTS.values()]}


@router.get("/agents/activity")
def agent_activity(c: Ctx = C, run_id: str | None = Query(None, pattern=r"^RUN-[A-Z0-9-]{3,40}$")):
    where, params = _run_scope(c)
    if run_id:
        where, params = where + " AND w.run_id=%s", [*params, run_id]
    r = rows(c.cur, f"SELECT s.step_id,s.run_id,s.agent_id,s.title,s.status,s.kind,s.started_at,w.title run_title,s.output->>'summary' summary FROM cc_agent_steps s JOIN cc_workflow_runs w USING (run_id) WHERE {where} ORDER BY s.step_id DESC LIMIT 24", params)
    return {"rows": r[::-1]}


@router.post("/agents/{agent_id}/run")
def run_agent(agent_id: str, body: Params, request: Request, explain: bool = True):
    """Run one agent on demand. The model is called after the database connection is returned to the pool."""
    actor = get_actor(request)
    require_capability(actor, "command_center", "Your role does not have access to the command platform.")
    t0 = time.time()
    with get_db_pool().connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        p = ag.authorise(cur, agent_id, actor, body)
        a = AGENTS[agent_id]
        out = a.fn(cur, p, actor)
        hospital = scope_hospital(cur, actor)
    data = out.model_dump()
    reasoning = ai.reason(a.id, a.responsibility, data, brief=a.brief, tier=a.tier) if a.reasoning and explain and data["evidence"] else None
    status = "degraded" if reasoning and reasoning["status"] != "available" else "completed"
    with get_db_pool().connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        step = record_agent_step(cur, actor, a, f"On demand: {a.name}", status, data, reasoning, hospital, p, t0)
    return {"agent": {"id": a.id, "name": a.name, "responsibility": a.responsibility, "boundary": a.boundary}, "status": status, "output": data, "reasoning": reasoning, "duration_ms": round((time.time() - t0) * 1000), "step_id": step}


def record_agent_step(cur, actor: dict, a, title: str, status: str, data: dict, reasoning: dict | None, hospital: str | None, p: dict, t0: float, extra: dict | None = None) -> int:
    """Store one agent run outside a workflow and add its audit record. Used by on-demand runs and by Sarah."""
    cur.execute("INSERT INTO cc_agent_steps(agent_id,title,kind,status,output,reasoning,requested_by,requested_role,hospital_id,patient_id,finished_at,duration_ms) VALUES (%s,%s,'agent',%s,%s,%s,%s,%s,%s,%s,NOW(),%s) RETURNING step_id",
                (a.id, title, status, wf.dumps({**data, "data": {}}), wf.dumps(reasoning) if reasoning else None, actor_label(actor), role_of(actor), hospital, p.get("patient_id"), round((time.time() - t0) * 1000)))
    step = cur.fetchone()["step_id"]
    audit(cur, actor, "agent", a.id, "AGENT_RUN", {}, {"step_id": step, "input": {k: v for k, v in p.items() if k != "text"}, "status": status, **(extra or {})})
    return step


class AskBody(Body):
    question: str = Field(min_length=2, max_length=600)
    history: list[dict[str, str]] = Field(default_factory=list, max_length=8)


ASK = [("C5", r"approv|decision|waiting|pending"), ("M3", r"recall|firmware"), ("M6", r"sla|work order|ticket|overdue|evidence"), ("S2", r"stock|supply|inventory|shipment|deliver"), ("S4", r"weather|storm|snow|rain|visit"),
       ("H2", r"adheren|missed|session|therapy"), ("H3", r"home device|patient device"), ("M4", r"risk of fail|failure risk|fail"), ("M2", r"device|equipment|pump|monitor|ventilator|ready"), ("S1", r"data quality|accura|wrong|mismatch"), ("C6", r"audit|record|who "), ("C2", r"workflow|running|progress"), ("S3", r"nearest|distance|route|hub")]


@router.post("/ask")
def ask(body: AskBody, request: Request):
    """S6: Gemini with read-only agent tools when configured; otherwise the matching agents answer directly."""
    import re
    actor = get_actor(request)
    require_capability(actor, "command_center", "Your role does not have access to the command platform.")
    allowed = load_policy()["agents"][role_of(actor)]
    if "S6" not in allowed:
        raise HTTPException(403, {"error": "Your role is not authorised to use this agent."})
    ids = Params(patient_id=(m := re.search(r"PAT\d{6}", body.question)) and m[0], device_id=(m := re.search(r"DEV\d{6}", body.question)) and m[0])

    def call(aid: str, params: Params) -> dict:
        with get_db_pool().connection() as conn, conn.cursor(row_factory=dict_row) as cur:
            a = AGENTS[aid]
            p = ag.authorise(cur, aid, actor, params)
            o = a.fn(cur, {k: v for k, v in p.items() if k in a.inputs}, actor)
            return {"agent": aid, "name": a.name, "summary": o.summary, "findings": o.findings[:8], "evidence": o.evidence[:10], "missing": o.missing[:3]}
    used: list[dict] = []
    answer, mode, note = None, "rules", None
    if ai.configured():
        from app.config import get_settings
        from app.gemini_provider import GeminiProviderError, generate_with_tools, provider_api_key
        s = get_settings()
        tools = [{"type": "function", "function": {"name": f"agent_{x}", "description": f"{AGENTS[x].name}: {AGENTS[x].responsibility} Read-only.", "parameters": {"type": "object", "properties": {
            k: {"type": "string"} for k in AGENTS[x].inputs if k in ("patient_id", "device_id")}, "required": [r] if (r := ag.REQUIRED.get(x)) in ("patient_id", "device_id") else [], "additionalProperties": False}}}
            for x in allowed if x not in ("S6", "S5", "C1", "C4")]

        def execute(name, args):
            try:
                r = call(name.removeprefix("agent_"), Params(**args))
                used.append(r)
                return r, name
            except HTTPException as exc:
                return {"error": wf._message(exc)}, f"{name} refused"
            except ValueError:
                return {"error": "Invalid identifier."}, f"{name} refused"
        msgs = [{"role": "assistant" if h.get("role") == "assistant" else "user", "content": str(h.get("content", ""))[:1500]} for h in body.history] + [{"role": "user", "content": body.question}]
        try:
            answer, _ = generate_with_tools(project=s.google_cloud_project.strip(), location=s.google_cloud_location.strip(), use_vertexai=s.google_genai_use_vertexai, api_key=provider_api_key(s), model=s.gemini_model.strip(),
                system_instruction=ai.GUARDRAILS + f" You are S6, answering a {load_policy()['personas'][role_of(actor)]['label']}. Use the tools for current facts and name the agents you used. If no tool covers the question, say so.",
                messages=msgs, tools=tools, tool_executor=execute, max_output_tokens=4096, max_transient_retries=1)
            mode = "gemini"
        except GeminiProviderError:
            note = "Gemini did not return a usable answer, so the matching agents answered directly."
            used.clear()
    else:
        note = "Gemini is not configured, so the matching agents answered directly from your records."
    if answer is None:
        q = body.question.lower()
        hits = [a for a, rx in ASK if a in allowed and re.search(rx, q)][:2]
        if ids.patient_id:
            hits = [a for a in ("H5", "H1") if a in allowed][:2]
        elif ids.device_id:
            hits = [a for a in ("M1", "M2", "H3") if a in allowed and ("device_id" in AGENTS[a].inputs)][:2]
        if hits:
            used += [call(a, ids) for a in hits]
            answer = "\n\n".join(u["summary"] + "".join(f"\n- {f}" for f in u["findings"][:5]) for u in used)
        else:
            answer = "I can answer questions about decisions, devices, recalls, work orders, supplies, visits and data quality that are in your scope. Try one of the suggestions, or include a patient or device id."
    with get_db_pool().connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        audit(cur, actor, "agent", "S6", "QUESTION_ANSWERED", {}, {"mode": mode, "agents": [u["agent"] for u in used]})
    return {"answer": answer, "mode": mode, "note": note, "agents": used}


# ------------------------------------------------------------------ persona home dashboards
def _device_split(ds):
    a, u = sum(d["use_state"] == "Available" for d in ds), sum(d["use_state"] == "In use" for d in ds)
    return [part("Available", a, "teal"), part("In use", u, "blue"), part("Not ready", len(ds) - a - u, "red")]


def _tickets(c: Ctx, hospital=None) -> list[dict]:
    ts = rows(c.cur, f"""SELECT t.*,d.device_type,d.manufacturer,d.model,d.operational_status,h.hospital_name,h.city,h.state,w.work_order_id,w.status wo_status,w.dispatch_date_utc,w.completion_date_utc,a.alarm_type,k.technician_name,k.specialization,r.recall_case_id,
        COALESCE((SELECT jsonb_object_agg(e.item,e.recorded_by) FROM cc_ticket_evidence e WHERE e.ticket_id=t.ticket_id),'{{}}'::jsonb) evidence
        FROM service_tickets t JOIN medical_devices d USING (device_id) JOIN hospitals h ON h.hospital_id=t.hospital_id LEFT JOIN device_alarms a ON a.alarm_id=t.alarm_id LEFT JOIN technician_master k ON k.technician_id=t.assigned_technician_id
        LEFT JOIN LATERAL (SELECT * FROM work_orders w WHERE w.ticket_id=t.ticket_id ORDER BY created_date_utc DESC LIMIT 1) w ON TRUE LEFT JOIN LATERAL (SELECT recall_case_id FROM recall_cases r WHERE r.device_id=t.device_id AND r.status='In Progress' LIMIT 1) r ON TRUE
        WHERE ({NON_CLOSED_TICKET} OR EXISTS (SELECT 1 FROM cc_ticket_evidence e WHERE e.ticket_id=t.ticket_id)) AND (%s::text IS NULL OR t.hospital_id=%s) ORDER BY t.ticket_created_utc DESC""", (hospital, hospital))
    for t in ts:
        t.update(sla(t))
        s = t["status"]
        t["stage"] = "Closed" if s.lower() in ("closed", "verified", "resolved") else "Evidence" if s == "On Site" and len(t["evidence"]) == 4 else "In progress" if s == "On Site" else "Scheduled" if s == "Dispatched" else "Open" if s == "Assigned" else "Proposed"
    return ts


@router.get("/home")
def home(c: Ctx = C):
    screen = load_policy()["personas"][c.role]["home"]
    dec = [need(a["title"], a["run_title"], "amber", "workflows", "Decide", run_id=a["run_id"]) for a in _approvals(c)]
    data, active = HOMES[c.role](c, dec), _active_runs(c)
    for n in data["needs"]:  # an item that is already being handled opens its workflow instead of starting a second one
        run = next((active[v] for k, v in (n.get("start") or {}).items() if k != "workflow" and v in active), None)
        if run:
            n.update(run_id=run, action="Open", note=f"{n['note']} · in progress", tone="blue", start=None)
    return {"screen": screen, **data}


def _active_runs(c: Ctx) -> dict[str, str]:
    where, params = _run_scope(c)
    return {r["subject_id"]: r["run_id"] for r in rows(c.cur, f"SELECT w.subject_id,w.run_id FROM cc_workflow_runs w WHERE {where} AND w.status IN ('running','awaiting_approval') ORDER BY w.created_at", params)}


def _h_coordinator(c, dec):
    h = c.hospital
    s = one(c.cur, """SELECT count(*) FILTER (WHERE session_status='Completed') done,count(*) FILTER (WHERE session_status='Missed') missed,count(*) FILTER (WHERE session_status='Scheduled' AND scheduled_datetime_utc>NOW()) due FROM therapy_sessions s JOIN patients p USING (patient_id) WHERE p.hospital_id=%s AND s.scheduled_datetime_utc BETWEEN NOW()-INTERVAL '7 days' AND NOW()+INTERVAL '7 days'""", (h,))
    pts = rows(c.cur, "SELECT patient_id FROM patients WHERE hospital_id=%s AND discharge_status<>'Discharged'", (h,))
    zones = {z: 0 for z in ZONES}
    for p in pts:
        zones[home_zone(p["patient_id"])] += 1
    missed = next(g for g in gp.care(c.cur, h) if g["code"] == "care_missed_session")
    visits = ag.visits_in_window(c.cur, h)
    seen = s["done"] + s["missed"]
    rate = round(100 * s["done"] / seen) if seen else None
    return {"kpis": [kpi("Patients in care", len(pts), "at your hospital", "blue", "care-plans"), kpi("Adherence", f"{rate}%" if rate is not None else "No data", "sessions done, last 7 days", "orange"), kpi("Missed sessions", missed["count"], "without a recovery plan", "red", "care-gaps"), kpi("Home visits", len(visits), "next 72 hours", "navy", "visits")],
            "charts": [{"type": "donut", "title": "Sessions this week", "sub": "Seven days back and ahead", "center": s["done"] + s["missed"] + s["due"], "unit": "sessions", "parts": [part("Completed", s["done"], "teal"), part("Missed", s["missed"], "red"), part("Upcoming", s["due"], "blue")]},
                       {"type": "bars", "title": "Patients by home zone", "sub": "Synthetic zones", "max": max(zones.values()) or 1, "bars": [{"label": k, "value": v, "text": str(v), "tone": "blue"} for k, v in zones.items()]},
                       _acuity_chart(c, "p.hospital_id=%s", [h])],
            "needs": dec + [need("Missed session", e["label"], "red", "coordination", "Recover", start={"workflow": "MISSED_THERAPY", "session_id": e["id"]}) for e in missed["evidence"]]}


def _acuity_chart(c, where, params):
    r = {x["acuity_level"]: x["n"] for x in rows(c.cur, f"SELECT acuity_level,count(*) n FROM patients p WHERE discharge_status<>'Discharged' AND {where} GROUP BY 1", params)}
    return {"type": "bars", "title": "Recorded acuity", "sub": "Patients in care", "max": max(r.values(), default=1), "bars": [{"label": k, "value": r.get(k, 0), "text": str(r.get(k, 0)), "tone": t} for k, t in (("Critical", "red"), ("High", "orange"), ("Moderate", "blue"), ("Low", "teal"))]}


def _priority(c) -> list[dict]:
    """Nurse worklist: recorded acuity, open high risks and device problems, highest first."""
    w, p = patient_filter(c.cur, c.actor)
    pts = rows(c.cur, f"""SELECT p.*,(SELECT count(*) FROM risk_register r WHERE r.patient_id=p.patient_id AND r.status='Open' AND r.severity IN ('Critical','High')) risks,
        (SELECT min(scheduled_datetime_utc) FROM therapy_sessions s WHERE s.patient_id=p.patient_id AND session_status='Scheduled' AND scheduled_datetime_utc>NOW()) next_at FROM patients p WHERE {w} AND p.discharge_status<>'Discharged'""", p)
    ds = {d["assigned_patient_id"]: d for d in devices(c.cur, "pa.patient_id=ANY(%s)", ([x["patient_id"] for x in pts],))}
    out = []
    for x in pts:
        d = ds.get(x["patient_id"])
        score = {"Critical": 60, "High": 40, "Moderate": 20}.get(x["acuity_level"], 5) + min(30, 15 * x["risks"]) + (10 if d and not d["ready"] else 0)
        out.append({"patient_id": x["patient_id"], "name": person(c.actor, x), "acuity": x["acuity_level"], "risks": x["risks"], "status": x["discharge_status"], "condition": x["primary_condition"], "next_at": x["next_at"], "score": score,
                    "device": d and {"device_id": d["device_id"], "device_type": d["device_type"], "ready": d["ready"], "blocks": [b for b in d["blocks"] if b != "in use by a patient"]}})
    return sorted(out, key=lambda x: (-x["score"], x["patient_id"]))


def _h_nurse(c, dec):
    pts = _priority(c)
    bad = [p for p in pts if p["device"] and not p["device"]["ready"]]
    n = one(c.cur, "SELECT * FROM nurses WHERE nurse_id=%s", (c.actor["nurseId"],))
    team = rows(c.cur, "SELECT full_name,current_patient_load l,patient_assignment_capacity cap FROM nurses WHERE hospital_id=%s AND employment_status='Active' ORDER BY full_name", (n["hospital_id"],))
    ses = rows(c.cur, "SELECT s.session_id,s.patient_id,s.delivery_mode,s.scheduled_datetime_utc,p.first_name,p.last_name FROM therapy_sessions s JOIN patients p USING (patient_id) JOIN nurse_patient_assignment a ON a.patient_id=p.patient_id AND a.active_status AND a.nurse_id=%s WHERE s.session_status='Scheduled' AND s.scheduled_datetime_utc BETWEEN NOW()-INTERVAL '12 hours' AND NOW()+INTERVAL '48 hours' ORDER BY 4", (n["nurse_id"],))
    return {"kpis": [kpi("My patients", len(pts), f"{n['shift']} shift", "blue", "patients"), kpi("Sessions", len(ses), "due in 48 hours", "navy"), kpi("Device issues", len(bad), "with my patients", "red", "tracker"), kpi("To confirm", len(dec), "at the bedside", "orange", "workflows")],
            "charts": [{"type": "bars", "title": "Patient priority", "sub": "Recorded signals, highest first", "max": 100, "bars": [{"label": p["name"], "value": p["score"], "text": str(p["score"]), "tone": "red" if p["score"] >= 60 else "orange" if p["score"] >= 40 else "blue", "patient_id": p["patient_id"]} for p in pts[:6]], "foot": "Acuity, open high risks and device readiness. Not a clinical score."},
                       _acuity_chart(c, "EXISTS (SELECT 1 FROM nurse_patient_assignment a WHERE a.patient_id=p.patient_id AND a.nurse_id=%s AND a.active_status)", [n["nurse_id"]]),
                       {"type": "bars", "title": "Team load", "sub": "Patients against capacity", "max": 1, "bars": [{"label": t["full_name"], "value": t["l"] / t["cap"], "text": f"{t['l']}/{t['cap']}", "tone": "red" if t["l"] >= t["cap"] else "orange" if t["l"] / t["cap"] > .8 else "teal"} for t in team]}],
            "sessions": [{**s, "name": person(c.actor, s)} for s in ses],
            "needs": dec + [need(f"{p['device']['device_type']} with {p['name']}", "; ".join(p["device"]["blocks"]), "red", "tracker", "View device" if any("ticket" in b for b in p["device"]["blocks"]) else "Report fault", start={"workflow": "DEVICE_FAILURE", "device_id": p["device"]["device_id"]} if not any("ticket" in b for b in p["device"]["blocks"]) else None) for p in bad]}


def _h_command(c, dec):
    occ = one(c.cur, "SELECT count(*) n,sum(occupied_beds) o,sum(licensed_beds) l,sum(icu_occupied_beds) io,sum(icu_beds) ib FROM hospitals")
    ts = _tickets(c)
    live = [t for t in ts if t["sla_state"] in ("breached", "at_risk")]
    al = rows(c.cur, "SELECT a.*,h.hospital_name FROM resilience_alerts a JOIN hospitals h USING (hospital_id) WHERE alert_status IN ('Active','Escalated') AND end_datetime_utc>NOW() ORDER BY start_datetime_utc DESC LIMIT 6")
    runs = {r["status"]: r["n"] for r in rows(c.cur, "SELECT status,count(*) n FROM cc_workflow_runs GROUP BY 1")}
    top = rows(c.cur, "SELECT hospital_name,occupied_beds,licensed_beds,occupancy_rate r FROM hospitals ORDER BY occupancy_rate DESC LIMIT 6")
    pend = rows(c.cur, "SELECT a.title,a.gate,a.requested_at,a.run_id,w.title run_title FROM cc_approvals a JOIN cc_workflow_runs w USING (run_id) WHERE a.status='pending' ORDER BY requested_at LIMIT 8")
    return {"kpis": [kpi("Hospitals", occ["n"], f"{round(100 * occ['o'] / occ['l'])}% of beds occupied", "blue", "gis"), kpi("Waiting decisions", len(pend), "across all sites", "orange", "escalations"), kpi("SLA at risk", len(live), "live work orders", "red", "escalations"), kpi("ICU occupancy", f"{round(100 * occ['io'] / occ['ib'])}%", f"{occ['io']} of {occ['ib']} beds", "navy", "analytics")],
            "charts": [{"type": "bars", "title": "Highest occupancy", "sub": "Share of licensed beds", "max": 1, "bars": [{"label": t["hospital_name"], "value": float(t["r"]), "text": f"{round(100 * float(t['r']))}%", "tone": "red" if t["r"] > .9 else "orange" if t["r"] > .8 else "teal"} for t in top]},
                       {"type": "donut", "title": "Workflows", "sub": "All sites", "center": sum(runs.values()), "unit": "started", "parts": [part("Completed", runs.get("completed", 0), "teal"), part("Waiting for a person", runs.get("awaiting_approval", 0), "orange"), part("Running", runs.get("running", 0), "blue"), part("Stopped or rejected", runs.get("failed", 0) + runs.get("rejected", 0), "red")]},
                       _shipments_chart(c)],
            "needs": dec + [need(p["title"], f"{p['run_title']} · waiting for {' or '.join(load_policy()['personas'][r]['label'] for r in load_policy()['approval_gates'][p['gate']])}", "amber", "workflows", "View", run_id=p["run_id"]) for p in pend]
            + [need(f"{t['ticket_id']} {'is past its SLA' if t['sla_state'] == 'breached' else 'is close to its SLA'}", f"{t['device_type']} at {t['hospital_name']}", "red", "escalations", "View") for t in live[:4]] + [need(a["title"], a["description"], "red", "escalations", "View") for a in al]}


def _shipments_chart(c):
    r = {x["shipment_status"]: x["n"] for x in rows(c.cur, f"SELECT shipment_status,count(*) n FROM logistics_shipments s WHERE {OPEN_SHIPMENT} AND estimated_delivery_utc>NOW()-INTERVAL '2 days' GROUP BY 1")}
    return {"type": "donut", "title": "Shipments in the live window", "sub": "Open, due from two days ago", "center": sum(r.values()), "unit": "open", "parts": [part("In transit", r.get("In Transit", 0), "blue"), part("At a hub", r.get("At Distribution Center", 0), "teal"), part("Delayed", r.get("Delayed", 0) + r.get("Exception", 0), "red")]}


def _h_biomed(c, dec):
    ds, ts = devices(c.cur, "d.hospital_id=%s", (c.hospital,)), _tickets(c, c.hospital)
    split = _device_split(ds)
    risk = sorted(((failure_risk(d)[0], d) for d in ds), key=lambda x: -x[0])[:6]
    prop = [t for t in ts if t["stage"] == "Proposed"]
    stage = {}
    for t in ts:
        stage[t["stage"]] = stage.get(t["stage"], 0) + 1
    ver = [t for t in ts if t["stage"] == "Evidence"]
    return {"kpis": [kpi("Devices", len(ds), "installed at your hospital", "blue", "asset-health"), kpi("Ready", f"{split[0]['value'] + split[1]['value']} of {len(ds)}", "available or in use", "navy", "tracker"), kpi("Not ready", split[2]["value"], "blocked from allocation", "red", "device-gaps"), kpi("Work orders", sum(t["stage"] != "Closed" for t in ts), f"{len(prop) + len(ver)} need you", "orange", "work-orders")],
            "charts": [{"type": "donut", "title": "Fleet status", "sub": "All device types", "center": split[0]["value"], "unit": "available", "parts": split},
                       {"type": "bars", "title": "Failure risk", "sub": "Top six (M4)", "max": 100, "bars": [{"label": f"{d['device_id']}", "value": s, "text": str(s), "tone": "red" if s >= 50 else "orange" if s >= 25 else "teal"} for s, d in risk], "foot": "Placeholder weights, not a trained model."},
                       {"type": "donut", "title": "Work orders", "sub": "By stage", "center": len(ts), "unit": "orders", "parts": [part(k, stage.get(k, 0), t) for k, t in (("Proposed", "orange"), ("Open", "blue"), ("Scheduled", "navy"), ("In progress", "violet"), ("Evidence", "amber"), ("Closed", "teal"))]}],
            "needs": dec + [need(f"Accept {t['ticket_id']}", f"{t['device_type']} {t['device_id']} · {t['alarm_type'] or 'service'}", "amber", "work-orders", "Review") for t in prop] + [need(f"Verify {t['ticket_id']}", f"{t['device_type']} {t['device_id']}: evidence is complete", "blue", "work-orders", "Verify") for t in ver]
            + [need(e["label"], "Recalled device outside quarantine", "red", "missions", "Respond", start={"workflow": "DEVICE_RECALL", "recall_case_id": e["id"]}) for e in gp.device(c.cur, c.hospital)[0]["evidence"][:4]]}


def _h_vendor(c, dec):
    ts = _tickets(c)
    st = {k: sum(t["sla_state"] == k for t in ts) for k in ("on_track", "at_risk", "breached", "backlog")}
    rc = rows(c.cur, "SELECT status,count(*) n FROM recall_cases GROUP BY 1")
    r = {x["status"]: x["n"] for x in rc}
    fw = one(c.cur, "SELECT * FROM firmware_campaigns ORDER BY selection_datetime_utc DESC LIMIT 1") or {}
    todo = [t for t in ts if t["sla_state"] in ("at_risk", "breached", "on_track") and t["stage"] in ("Open", "Scheduled", "In progress")]
    return {"kpis": [kpi("Open recalls", r.get("Open", 0) + r.get("In Progress", 0), "across the installed base", "red", "service"), kpi("Live work orders", len(todo), "to schedule or finish", "blue", "work-orders"), kpi("SLA at risk", st["at_risk"] + st["breached"], "live orders", "orange", "work-orders"), kpi("Firmware", f"{fw.get('success_count', 0)} of {fw.get('selected_device_count', 0)}", fw.get("target_firmware_version", "no campaign"), "navy", "service")],
            "charts": [{"type": "donut", "title": "Recalls", "sub": "By status", "center": sum(r.values()), "unit": "cases", "parts": [part("Open", r.get("Open", 0), "red"), part("In progress", r.get("In Progress", 0), "orange"), part("Closed", r.get("Closed", 0), "teal")]},
                       {"type": "donut", "title": "Firmware campaign", "sub": fw.get("campaign_name", ""), "center": fw.get("success_count", 0), "unit": "updated", "parts": [part("Updated", fw.get("success_count", 0), "teal"), part("Offline", fw.get("offline_count", 0), "orange"), part("Rolled back", fw.get("failed_rollback_count", 0), "red"), part("Excluded", fw.get("excluded_count", 0), "blue")]},
                       {"type": "donut", "title": "Service commitments", "sub": "Open tickets", "center": st["on_track"] + st["at_risk"] + st["breached"], "unit": "live", "parts": [part("On track", st["on_track"], "teal"), part("At risk", st["at_risk"], "orange"), part("Breached", st["breached"], "red"), part("Historical backlog", st["backlog"], "blue")]}],
            "needs": [need(f"{t['ticket_id']} · {t['device_type']}", f"{t['hospital_name']} · {t['stage'].lower()} · {t['minutes_left']} min to SLA", "red" if t["sla_state"] == "breached" else "amber" if t["sla_state"] == "at_risk" else "blue", "work-orders", "Open") for t in sorted(todo, key=lambda t: t["minutes_left"])]}


def _h_logistics(c, dec):
    low = rows(c.cur, "SELECT i.*,d.name FROM inventory i JOIN distribution_centers d USING (distribution_center_id) ORDER BY available_qty::float/reorder_threshold LIMIT 6")
    q = {x["status"]: x["n"] for x in rows(c.cur, "SELECT status,count(*) n FROM cc_requisitions GROUP BY 1")}
    below = scalar(c.cur, "SELECT count(*) FROM inventory WHERE available_qty<=reorder_threshold")
    late = rows(c.cur, f"SELECT s.*,h.hospital_name FROM logistics_shipments s JOIN hospitals h ON h.hospital_id=s.destination_hospital_id WHERE {OPEN_SHIPMENT} AND shipment_status IN ('Delayed','Exception') AND estimated_delivery_utc>NOW()-INTERVAL '2 days' ORDER BY (priority='Critical') DESC,estimated_delivery_utc LIMIT 6")
    reqs = rows(c.cur, "SELECT r.*,d.name FROM cc_requisitions r JOIN distribution_centers d USING (distribution_center_id) WHERE status IN ('need_approval','order_approval') ORDER BY created_at LIMIT 8")
    live = _shipments_chart(c)
    return {"kpis": [kpi("Below reorder point", below, "item and hub pairs", "red", "procurement"), kpi("Open shipments", live["center"], "in the live window", "navy", "shipments"), kpi("Delayed", len(late), "need a response", "orange", "shipments"), kpi("Requisitions", q.get("need_approval", 0) + q.get("order_approval", 0), "waiting for a decision", "blue", "procurement")],
            "charts": [{"type": "bars", "title": "Lowest stock cover", "sub": "Available against reorder point", "max": 2, "bars": [{"label": f"{i['item_name']} · {i['name'].split()[0]}", "value": i["available_qty"] / i["reorder_threshold"], "text": f"{i['available_qty'] / i['reorder_threshold']:.1f}x", "tone": "red" if i["available_qty"] <= i["reorder_threshold"] else "teal"} for i in low]}, live,
                       {"type": "donut", "title": "Requisitions", "sub": "By status", "center": sum(q.values()), "unit": "total", "parts": [part("Need approval", q.get("need_approval", 0), "orange"), part("Order approval", q.get("order_approval", 0), "violet"), part("Ordered", q.get("ordered", 0), "blue"), part("Received", q.get("received", 0), "teal")]}],
            "needs": dec + [need(f"{s['supply_category']} for {s['hospital_name']}", f"{s['shipment_id']} · {s['priority']} · {s['shipment_status'].lower()}", "red" if s["priority"] == "Critical" else "amber", "shipments", "Respond") for s in late] + [need(f"{r['item_name']} at {r['name']}", f"Requisition {r['requisition_id']} · {r['status'].replace('_', ' ')}", "amber", "procurement", "Review") for r in reqs]}


def _h_head(c, dec):
    h = c.hospital
    H = (h, h)
    ds = devices(c.cur, "(%s::text IS NULL OR d.hospital_id=%s)", H)
    split = _device_split(ds)
    n = rows(c.cur, "SELECT * FROM nurses WHERE (%s::text IS NULL OR hospital_id=%s) ORDER BY current_patient_load::float/patient_assignment_capacity DESC,nurse_id", H)
    runs = {r["status"]: r["n"] for r in rows(c.cur, "SELECT status,count(*) n FROM cc_workflow_runs WHERE (%s::text IS NULL OR hospital_id=%s) GROUP BY 1", H)}
    pts = scalar(c.cur, "SELECT count(*) FROM patients WHERE (%s::text IS NULL OR hospital_id=%s) AND discharge_status<>'Discharged'", H)
    g = [x for x in gp.care(c.cur, h) if x["count"] and x["severity"] in ("Critical", "High")]
    where = "This hospital" if h else "All hospitals"
    return {"kpis": [kpi("Patients", pts, f"in care · {len(n)} nurses", "blue", "patients"), kpi("Waiting for you", len(dec), "your decision", "orange", "workflows"), kpi("Serious gaps", len(g), "critical or high", "red", "care-gaps"), kpi("Equipment ready", f"{round(100 * (split[0]['value'] + split[1]['value']) / max(1, len(ds)))}%", f"{len(ds)} devices", "navy", "tracker")],
            "charts": [{"type": "donut", "title": "Workflows", "sub": where, "center": sum(runs.values()), "unit": "started", "parts": [part("Waiting for a person", runs.get("awaiting_approval", 0), "orange"), part("Running", runs.get("running", 0), "blue"), part("Completed", runs.get("completed", 0), "teal"), part("Stopped", runs.get("failed", 0) + runs.get("rejected", 0), "red")]},
                       {"type": "bars", "title": "Staffing load", "sub": "Patients against capacity" + ("" if h else ", highest across all hospitals"), "max": 1, "bars": [{"label": x["full_name"], "value": x["current_patient_load"] / x["patient_assignment_capacity"], "text": f"{x['current_patient_load']}/{x['patient_assignment_capacity']}", "tone": "red" if x["current_patient_load"] >= x["patient_assignment_capacity"] else "teal"} for x in n[:6]]},
                       {"type": "donut", "title": "Device readiness", "sub": "All device types", "center": split[0]["value"], "unit": "available", "parts": split}],
            "needs": dec + [need(x["title"], f"{x['count']} found · {x['evidence'][0]['label']}", "red", "care-gaps", "Review") for x in g]}


HOMES = {"Patient Care Coordinator": _h_coordinator, "Nurse": _h_nurse, "Healthcare Command Lead": _h_command, "Biomedical Engineer Manager": _h_biomed, "Vendor Service Manager": _h_vendor, "Logistics Manager": _h_logistics, "Head Nurse": _h_head, "Administrator": lambda c, d: {"kpis": [], "charts": [], "needs": []}}


# ------------------------------------------------------------------ patients and care plans
@router.get("/patients")
def patients(c: Ctx = C, q: str = Query("", max_length=60), acuity: Literal["", "Critical", "High", "Moderate", "Low"] = "", discharged: bool = False):
    require_screen(c.actor, "patients", "care-plans")
    w, p = patient_filter(c.cur, c.actor)
    like = f"%{q.replace('%', '').replace('_', '')}%"
    r = rows(c.cur, f"""SELECT p.patient_id,p.first_name,p.last_name,p.age,p.acuity_level,p.risk_score,p.discharge_status,p.primary_condition,p.encounter_type,p.assigned_nurse_id,n.full_name nurse,e.therapy_episode_id,e.status episode,e.care_plan_tier,
        (SELECT count(*) FROM intervention_cases i WHERE i.patient_id=p.patient_id AND i.status IN ('Open','Assigned')) cases,(SELECT count(*) FROM risk_register x WHERE x.patient_id=p.patient_id AND x.status='Open') risks
        FROM patients p JOIN nurses n ON n.nurse_id=p.assigned_nurse_id LEFT JOIN LATERAL (SELECT * FROM therapy_episodes e WHERE e.patient_id=p.patient_id ORDER BY (e.status='Active') DESC LIMIT 1) e ON TRUE
        WHERE {w} AND (%s OR p.discharge_status<>'Discharged') AND (%s='' OR p.acuity_level=%s) AND (p.patient_id ILIKE %s OR p.first_name||' '||p.last_name ILIKE %s OR p.primary_condition ILIKE %s)
        ORDER BY CASE p.acuity_level WHEN 'Critical' THEN 0 WHEN 'High' THEN 1 WHEN 'Moderate' THEN 2 ELSE 3 END,p.patient_id LIMIT 300""", [*p, discharged, acuity, acuity, like, like, like])
    for x in r:
        x["name"] = person(c.actor, x)
        x["zone"] = home_zone(x["patient_id"])
    return {"rows": r}


@router.get("/patients/{patient_id}")
def patient(patient_id: str, c: Ctx = C):
    require_screen(c.actor, "patients", "care-plans")
    p, q = assert_patient(c.cur, c.actor, patient_id), (patient_id,)
    audit(c.cur, c.actor, "patients", patient_id, "PATIENT_VIEWED")
    p["name"], p["zone"] = person(c.actor, p), home_zone(patient_id)
    ds = devices(c.cur, "pa.patient_id=%s", q)
    return {"patient": p, "nurse": one(c.cur, "SELECT nurse_id,full_name,specialty,shift,employment_status FROM nurses WHERE nurse_id=%s", (p["assigned_nurse_id"],)), "episodes": rows(c.cur, "SELECT * FROM therapy_episodes WHERE patient_id=%s ORDER BY start_datetime_utc DESC", q),
            "sessions": rows(c.cur, "SELECT * FROM therapy_sessions WHERE patient_id=%s ORDER BY scheduled_datetime_utc DESC LIMIT 20", q), "risks": rows(c.cur, "SELECT * FROM risk_register WHERE patient_id=%s ORDER BY identified_datetime_utc DESC", q),
            "interventions": rows(c.cur, "SELECT i.*,n.full_name nurse FROM intervention_cases i JOIN nurses n ON n.nurse_id=i.assigned_nurse_id WHERE patient_id=%s ORDER BY created_datetime_utc DESC", q), "devices": [{k: d[k] for k in ("device_id", "device_type", "zone_label", "ready", "blocks", "health_score", "open_alarms", "open_ticket_id")} for d in ds],
            "supplies": rows(c.cur, "SELECT * FROM patient_supply_plan WHERE patient_id=%s", q), "tiers": TIERS}


TIERS = ["Standard", "Enhanced", "Intensive"]


class PlanBody(Body):
    care_plan_tier: Literal["Standard", "Enhanced", "Intensive"] | None = None
    follow_up_hours: int | None = Field(None, ge=1, le=720)
    mode: Literal["Home visit", "In-person", "Remote"] = "Remote"


@router.post("/care-plans/{episode_id}")
def update_plan(episode_id: str, body: PlanBody, c: Ctx = C):
    require_action(c.actor, "care_plan_update")
    e = one(c.cur, "SELECT * FROM therapy_episodes WHERE therapy_episode_id=%s FOR UPDATE", (episode_id,))
    if not e:
        raise HTTPException(404, {"error": "Care plan not found."})
    assert_patient(c.cur, c.actor, e["patient_id"])
    if e["status"] != "Active":
        raise HTTPException(409, {"error": "Only an active care plan can be changed."})
    if body.care_plan_tier:
        c.cur.execute("UPDATE therapy_episodes SET care_plan_tier=%s WHERE therapy_episode_id=%s", (body.care_plan_tier, episode_id))
        audit(c.cur, c.actor, "therapy_episodes", episode_id, "CARE_PLAN_UPDATED", {"tier": e["care_plan_tier"]}, {"tier": body.care_plan_tier})
    if body.follow_up_hours:
        sid = new_id("SES")
        c.cur.execute("INSERT INTO therapy_sessions VALUES (%s,%s,%s,NOW()+make_interval(hours=>%s),'Scheduled',%s,NULL)", (sid, episode_id, e["patient_id"], body.follow_up_hours, body.mode))
        audit(c.cur, c.actor, "therapy_sessions", sid, "FOLLOW_UP_BOOKED", {}, {"patient_id": e["patient_id"], "mode": body.mode, "in_hours": body.follow_up_hours})
    return {"status": "saved"}


class StatusBody(Body):
    status: Literal["Assigned", "Completed", "Closed", "Missed", "Mitigated"]


@router.post("/interventions/{case_id}/status")
def intervention_status(case_id: str, body: StatusBody, c: Ctx = C):
    require_action(c.actor, "visit_update")
    i = one(c.cur, "SELECT * FROM intervention_cases WHERE intervention_id=%s FOR UPDATE", (case_id,))
    if not i:
        raise HTTPException(404, {"error": "Case not found."})
    assert_patient(c.cur, c.actor, i["patient_id"])
    if body.status not in ("Assigned", "Completed", "Closed") or i["status"] in ("Completed", "Closed"):
        raise HTTPException(409, {"error": "This case cannot move to that status."})
    c.cur.execute("UPDATE intervention_cases SET status=%s WHERE intervention_id=%s", (body.status, case_id))
    audit(c.cur, c.actor, "intervention_cases", case_id, "INTERVENTION_UPDATED", {"status": i["status"]}, {"status": body.status})
    return {"status": body.status}


@router.post("/sessions/{session_id}/status")
def session_status(session_id: str, body: StatusBody, c: Ctx = C):
    require_action(c.actor, "visit_update")
    s = one(c.cur, "SELECT * FROM therapy_sessions WHERE session_id=%s FOR UPDATE", (session_id,))
    if not s:
        raise HTTPException(404, {"error": "Session not found."})
    assert_patient(c.cur, c.actor, s["patient_id"])
    if body.status not in ("Completed", "Missed") or s["session_status"] != "Scheduled":
        raise HTTPException(409, {"error": "Only a scheduled session can be completed or marked as missed."})
    c.cur.execute("UPDATE therapy_sessions SET session_status=%s WHERE session_id=%s", (body.status, session_id))
    audit(c.cur, c.actor, "therapy_sessions", session_id, f"SESSION_{body.status.upper()}", {"status": "Scheduled"}, {"status": body.status})
    if body.status == "Missed":
        h = scalar(c.cur, "SELECT hospital_id FROM patients WHERE patient_id=%s", (s["patient_id"],))
        notify(c.cur, "Patient Care Coordinator", "high", "Session marked as missed", f"{s['patient_id']} · {s['delivery_mode']}", hospital_id=h, screen="coordination", dedupe=f"missed:{session_id}")
    return {"status": body.status}


# ------------------------------------------------------------------ weather and visits
Preset = Literal["clear", "rain", "storm", "ice", "heat", "fog"]


def _advice(c: Ctx, hospital_id: str, preset) -> tuple[list[dict], str | None]:
    out, err = [], None
    for v in ag.visits_in_window(c.cur, hospital_id):
        z = home_zone(v["patient_id"])
        try:
            a = weather.at_time(weather.forecast(*zone_point(v["city"], v["state"], z), preset), v["scheduled_datetime_utc"]) if zone_point(v["city"], v["state"], z) else None
        except weather.WeatherUnavailable as exc:
            a, err = None, str(exc)
        if c.role == "Nurse" and v["assigned_nurse_id"] != c.actor["nurseId"]:
            continue
        out.append({"session_id": v["session_id"], "patient_id": v["patient_id"], "name": person(c.actor, v), "zone": z, "city": v["city"], "at": v["scheduled_datetime_utc"], "nurse": v["nurse_name"], "nurse_id": v["assigned_nurse_id"], "acuity": v["acuity_level"], "weather": a, "decision": v["decision"]})
    return out, err


@router.get("/visits")
def visits(c: Ctx = C, preset: Preset | None = None):
    require_screen(c.actor, "visits", "field-phone", "my-shift", "command-center")
    r, err = _advice(c, c.hospital or HOME_HOSPITAL, preset)
    return {"rows": r, "weather_error": err, "preset": preset}


class VisitBody(Body):
    decision: Literal["keep", "remote", "defer"]
    preset: Preset | None = None


@router.post("/visits/{session_id}/decision")
def visit_decision(session_id: str, body: VisitBody, c: Ctx = C):
    require_action(c.actor, "visit_update")
    s = one(c.cur, "SELECT s.patient_id,p.hospital_id FROM therapy_sessions s JOIN patients p USING (patient_id) WHERE s.session_id=%s", (session_id,))
    if not s:
        raise HTTPException(404, {"error": "Session not found."})
    assert_patient(c.cur, c.actor, s["patient_id"])
    v = next((x for x in _advice(c, c.hospital or s["hospital_id"], body.preset)[0] if x["session_id"] == session_id), None)
    wx = v and v["weather"]
    wf.decide_visit(c.cur, c.actor, session_id, body.decision, {**{k: wx[k] for k in ("risk", "level", "reasons")}, "source": body.preset or "live"} if wx else None)
    return {"status": "saved"}


@router.get("/nurse-match/{patient_id}")
def nurse_match(patient_id: str, c: Ctx = C):
    require_screen(c.actor, "visits", "workforce")
    p = assert_patient(c.cur, c.actor, patient_id)
    o = AGENTS["H6"].fn(c.cur, {"patient_id": patient_id}, c.actor)
    return {"specialty": o.data["specialty"], "candidates": o.data["candidates"], "excluded": o.data["excluded"], "current": p["assigned_nurse_id"], "limits": o.missing}


@router.get("/weather")
def weather_view(c: Ctx = C, city: str = Query("Boston, MA", max_length=60), preset: Preset | None = None):
    if city not in CITY:
        raise HTTPException(422, {"error": "Choose a listed city."})
    name, state = city.rsplit(", ", 1)
    try:
        zones, centre = [], None
        for z in ZONES:
            f = weather.forecast(*zone_point(name, state, z), preset)
            zones.append({"zone": z, "now": f["hours"][0], "hours": f["hours"][:12], "worst": weather.worst(f, 12)})
            centre = f if z == "Central" else centre
        # "current" is Open-Meteo's latest analysis for the city centre; "daily" is the forecast by local date.
        src = {"source": centre["source"], "label": centre["label"], "fetched_at": centre.get("fetched_at"), "cached": centre.get("cached", False),
               "timezone": centre.get("timezone"), "timezone_abbreviation": centre.get("timezone_abbreviation"),
               "current": centre.get("current"), "daily": centre.get("daily", [])}
    except weather.WeatherUnavailable as exc:
        return {"available": False, "error": str(exc), "cities": sorted(CITY), "presets": {k: v[0] for k, v in weather.PRESETS.items()}}
    ships = rows(c.cur, f"SELECT s.shipment_id,s.supply_category,s.priority,s.shipment_status,s.estimated_delivery_utc,h.hospital_name FROM logistics_shipments s JOIN hospitals h ON h.hospital_id=s.destination_hospital_id WHERE {OPEN_SHIPMENT} AND h.city=%s AND h.state=%s AND estimated_delivery_utc BETWEEN NOW() AND NOW()+INTERVAL '48 hours' ORDER BY 5 LIMIT 20", (name, state)) if c.role != "Nurse" else []
    return {"available": True, **src, "zones": zones, "cities": sorted(CITY), "presets": {k: v[0] for k, v in weather.PRESETS.items()}, "shipments": ships}


# ------------------------------------------------------------------ devices, campus and region
def _dev(d, patient=True):
    keys = ["device_id", "device_type", "manufacturer", "model", "serial_number", "hospital_id", "hospital_name", "location_unit", "operational_status", "health_score", "battery_percent", "temperature_c", "last_maintenance_date", "next_maintenance_due", "telemetry_timestamp_utc", "zone", "zone_label", "floor", "ready", "available", "use_state", "blocks", "recall_case_id", "open_ticket_id", "open_alarms"]
    out = {k: d[k] for k in keys}
    out["risk"], out["risk_why"] = failure_risk(d)
    out["patient_id"] = d["assigned_patient_id"] if patient else None
    out["with_patient"] = bool(d["assigned_patient_id"])
    return out


@router.get("/devices")
def list_devices(c: Ctx = C, hospital_id: str | None = Query(None, pattern=r"^HOSP\d{4}$")):
    require_screen(c.actor, "asset-health", "tracker", "gis", "twin3d", "missions", "patients")
    h = c.hospital or hospital_id or "HOSP0034"
    if hospital_id:
        assert_hospital(c.cur, c.actor, hospital_id)
    see = c.role in ("Nurse", "Head Nurse", "Patient Care Coordinator", "Biomedical Engineer Manager")
    ds = [_dev(d, see) for d in devices(c.cur, "d.hospital_id=%s", (h,))]
    if c.role == "Nurse":
        mine = {x["patient_id"] for x in rows(c.cur, "SELECT patient_id FROM nurse_patient_assignment WHERE nurse_id=%s AND active_status", (c.actor["nurseId"],))}
        for d in ds:
            d["mine"] = d["patient_id"] in mine
            if d["patient_id"] and not d["mine"]:
                d["patient_id"] = None
    asof = scalar(c.cur, "SELECT max(telemetry_timestamp_utc) FROM medical_devices")
    alerts = [{"severity": "Critical", "device_id": d["device_id"], "text": f"{d['device_type']} {d['device_id']} is recalled and outside quarantine"} for d in ds if d["recall_case_id"] and d["zone"] != "QUARANTINE"] + \
             [{"severity": "High", "device_id": d["device_id"], "text": f"{d['device_type']} {d['device_id']} is in {d['zone_label']} but not ready: {d['blocks'][0]}"} for d in ds if not d["ready"] and d["zone"].endswith(":store")] + \
             [{"severity": "Medium", "device_id": d["device_id"], "text": f"{d['device_type']} {d['device_id']} has no reading in the last 24 hours of data"} for d in ds if (asof - d["telemetry_timestamp_utc"]).total_seconds() > 86400]
    return {"rows": ds, "hospital": one(c.cur, "SELECT hospital_id,hospital_name,city,state FROM hospitals WHERE hospital_id=%s", (h,)), "units": UNIT_FLOOR, "alerts": alerts, "telemetry_as_of": asof}


class MoveBody(Body):
    zone: str = Field(pattern=r"^(WORKSHOP|PORTER|QUARANTINE|(ICU|Cardiology|Med-Surg|OR|Radiology|ED):store)$")


@router.post("/devices/{device_id}/move")
def move_device(device_id: str, body: MoveBody, c: Ctx = C):
    require_action(c.actor, "preposition")
    c.cur.execute("SELECT 1 FROM medical_devices WHERE device_id=%s FOR UPDATE", (device_id,))
    d = device(c.cur, device_id)
    assert_hospital(c.cur, c.actor, d["hospital_id"])
    if d["assigned_patient_id"]:
        raise HTTPException(409, {"error": "This device is with a patient. Use a device workflow to replace it first."})
    if body.zone.endswith(":store") and not d["available"]:
        raise HTTPException(409, {"error": f"Only a ready device can go to a clean store: {d['blocks'][0]}."})
    if d["recall_case_id"] and body.zone != "QUARANTINE":
        raise HTTPException(409, {"error": "A recalled device can only move to quarantine."})
    wf.place(c.cur, c.actor, device_id, body.zone)
    audit(c.cur, c.actor, "medical_devices", device_id, "DEVICE_MOVED", {"zone": d["zone"]}, {"zone": body.zone})
    return {"zone": body.zone, "label": zone_label(body.zone), "metres": campus_metres(d["zone"], body.zone)}


@router.get("/region")
def region(c: Ctx = C):
    require_screen(c.actor, "gis")
    hs = []
    for h in rows(c.cur, "SELECT hospital_id,hospital_name,city,state,occupancy_rate FROM hospitals ORDER BY 1"):
        pt = city_point(h["city"], h["state"])
        i = len([x for x in hs if x["city"] == h["city"]])  # fan out hospitals that share a city centre
        hs.append({**h, "lat": pt[0] + (i % 3) * .05, "lon": pt[1] + (i // 3) * .06 + (i % 3) * .03, "home": h["hospital_id"] == c.hospital})
    pos = {h["hospital_id"]: (h["lat"], h["lon"]) for h in hs}
    dcs = rows(c.cur, "SELECT distribution_center_id,name,city,state,latitude::float lat,longitude::float lon,operational_status FROM distribution_centers")
    dc = {d["distribution_center_id"]: (d["lat"], d["lon"]) for d in dcs}
    ships = []
    live = rows(c.cur, f"SELECT shipment_id,supply_category,priority,shipment_status,estimated_delivery_utc,destination_hospital_id,distribution_center_id,created_datetime_utc FROM logistics_shipments s WHERE {OPEN_SHIPMENT} AND estimated_delivery_utc>NOW()-INTERVAL '2 days' AND (%s::text IS NULL OR destination_hospital_id=%s) ORDER BY 5 LIMIT 60", (c.hospital, c.hospital))
    # Route from the hub to the hospital's city centre, the public point the map uses, in one provider request.
    centre = {h["hospital_id"]: city_point(h["city"], h["state"]) for h in hs}
    trips = routes([(dc[s["distribution_center_id"]], centre[s["destination_hospital_id"]]) for s in live])
    for s in live:
        a, b = dc[s["distribution_center_id"]], pos[s["destination_hospital_id"]]
        done = max(0.03, min(.97, (utcnow() - s["created_datetime_utc"]) / max(timedelta(hours=1), s["estimated_delivery_utc"] - s["created_datetime_utc"]))) if s["shipment_status"] == "In Transit" else 0.03
        ships.append({**s, "path": [a, b], "at": [a[0] + (b[0] - a[0]) * done, a[1] + (b[1] - a[1]) * done], **trips[(a, centre[s["destination_hospital_id"]])]})
    homes = []
    if c.role in ("Nurse", "Patient Care Coordinator", "Head Nurse"):
        w, p = patient_filter(c.cur, c.actor)
        for x in rows(c.cur, f"SELECT p.* FROM patients p WHERE {w} AND p.discharge_status<>'Discharged'", p):
            z = home_zone(x["patient_id"]); pt = zone_point(x["city"], x["state"], z)
            j = sum(map(ord, x["patient_id"]))
            homes.append({"patient_id": x["patient_id"], "name": person(c.actor, x), "acuity": x["acuity_level"], "zone": z, "lat": pt[0] + (j % 7 - 3) * .008, "lon": pt[1] + (j % 5 - 2) * .012})
    risk = [{**a, "lat": pos[a["hospital_id"]][0], "lon": pos[a["hospital_id"]][1]} for a in rows(c.cur, "SELECT alert_id,hospital_id,alert_type,severity,title FROM resilience_alerts WHERE alert_status IN ('Active','Escalated') AND end_datetime_utc>NOW() LIMIT 40")]
    return {"hospitals": hs, "hubs": dcs, "shipments": ships, "homes": homes, "alerts": risk, "routing": routing.status(), "note": "Hospitals are shown at their city centre because the recorded coordinates do not match the cities. Homes are synthetic zone positions. Shipment positions are estimated from times, not tracked. Distances are road routes when the routing provider answers, otherwise labelled estimates."}


# ------------------------------------------------------------------ work orders
@router.get("/work-orders")
def work_orders(c: Ctx = C):
    require_screen(c.actor, "work-orders", "service", "escalations")
    return {"rows": _tickets(c, c.hospital), "evidence_items": EVIDENCE_ITEMS}


def _ticket(c, tid):
    t = one(c.cur, "SELECT * FROM service_tickets WHERE ticket_id=%s FOR UPDATE", (tid,))
    if not t:
        raise HTTPException(404, {"error": "Ticket not found."})
    assert_hospital(c.cur, c.actor, t["hospital_id"])
    if t["status"].lower() in ("closed", "verified", "resolved"):
        raise HTTPException(409, {"error": "This ticket is already closed."})
    return t


def _to(c, t, status, wo=None, extra=""):
    c.cur.execute("UPDATE service_tickets SET status=%s WHERE ticket_id=%s", (status, t["ticket_id"]))
    c.cur.execute("INSERT INTO ticket_status_history VALUES (%s,%s,%s,clock_timestamp(),%s,NULL)", (new_id("TSE"), t["ticket_id"], status, t["assigned_technician_id"]))
    if wo:
        c.cur.execute(f"UPDATE work_orders SET status=%s{extra} WHERE ticket_id=%s AND status<>'Closed'", (wo, t["ticket_id"]))
    audit(c.cur, c.actor, "service_tickets", t["ticket_id"], f"TICKET_{status.upper().replace(' ', '_')}", {"status": t["status"]}, {"status": status})


@router.get("/tickets/{ticket_id}/technicians")
def ticket_technicians(ticket_id: str, c: Ctx = C):
    require_action(c.actor, "work_order_schedule")
    t = one(c.cur, "SELECT * FROM service_tickets WHERE ticket_id=%s", (ticket_id,))
    if not t:
        raise HTTPException(404, {"error": "Ticket not found."})
    assert_hospital(c.cur, c.actor, t["hospital_id"])
    return {"rows": technician_options(c.cur, device(c.cur, t["device_id"]), 8)}


class ScheduleBody(Body):
    technician_id: str = Field(pattern=r"^TEC\d{3}$")


@router.post("/tickets/{ticket_id}/schedule")
def schedule_ticket(ticket_id: str, body: ScheduleBody, c: Ctx = C):
    require_action(c.actor, "work_order_schedule")
    t = _ticket(c, ticket_id)
    if t["status"] not in ("Assigned", "Dispatched"):
        raise HTTPException(409, {"error": "Only an accepted work order can be scheduled."})
    if body.technician_id not in [x["technician_id"] for x in technician_options(c.cur, device(c.cur, t["device_id"]), 50)]:
        raise HTTPException(422, {"error": "Choose a free technician with the right specialism."})
    if body.technician_id != t["assigned_technician_id"]:
        c.cur.execute("UPDATE technician_master SET current_workload=GREATEST(0,current_workload-1) WHERE technician_id=%s", (t["assigned_technician_id"],))
        c.cur.execute("UPDATE technician_master SET current_workload=current_workload+1 WHERE technician_id=%s", (body.technician_id,))
    c.cur.execute("UPDATE service_tickets SET assigned_technician_id=%s WHERE ticket_id=%s", (body.technician_id, ticket_id))
    c.cur.execute("UPDATE work_orders SET technician_id=%s WHERE ticket_id=%s AND status<>'Closed'", (body.technician_id, ticket_id))
    _to(c, {**t, "assigned_technician_id": body.technician_id}, "Dispatched", "Scheduled", ",dispatch_date_utc=NOW()")
    return {"status": "Dispatched"}


@router.post("/tickets/{ticket_id}/accept")
def accept_ticket(ticket_id: str, c: Ctx = C):
    require_action(c.actor, "work_order_verify")
    t = _ticket(c, ticket_id)
    if t["status"] not in ("Identified", "Assessed"):
        raise HTTPException(409, {"error": "This work order is already accepted."})
    _to(c, t, "Assigned", "Open")
    notify(c.cur, "Vendor Service Manager", "medium", f"Work order for {t['device_id']} accepted", f"{t['ticket_id']} is ready to schedule.", screen="work-orders")
    return {"status": "Assigned"}


@router.post("/tickets/{ticket_id}/begin")
def start_ticket(ticket_id: str, c: Ctx = C):
    require_action(c.actor, "work_order_progress")
    t = _ticket(c, ticket_id)
    if t["status"] != "Dispatched":
        raise HTTPException(409, {"error": "Schedule a technician before starting work."})
    _to(c, t, "On Site", "In Progress")
    return {"status": "On Site"}


class EvidenceBody(Body):
    item: Literal["fault_confirmed", "work_performed", "safety_test", "device_cleaned"]
    note: str = Field("", max_length=300)


@router.post("/tickets/{ticket_id}/evidence")
def add_evidence(ticket_id: str, body: EvidenceBody, c: Ctx = C):
    require_action(c.actor, "work_order_progress")
    t = _ticket(c, ticket_id)
    if t["status"] != "On Site":
        raise HTTPException(409, {"error": "Evidence is recorded while work is in progress."})
    c.cur.execute("INSERT INTO cc_ticket_evidence(ticket_id,item,note,recorded_by) VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING", (ticket_id, body.item, body.note or None, actor_label(c.actor)))
    if not c.cur.rowcount:
        raise HTTPException(409, {"error": "This evidence is already recorded."})
    n = scalar(c.cur, "SELECT count(*) FROM cc_ticket_evidence WHERE ticket_id=%s", (ticket_id,))
    audit(c.cur, c.actor, "service_tickets", ticket_id, "EVIDENCE_RECORDED", {}, {"item": body.item, "note": body.note})
    if n == 4:
        notify(c.cur, "Biomedical Engineer Manager", "medium", f"{ticket_id} is ready to verify", f"All evidence is recorded for {t['device_id']}.", hospital_id=t["hospital_id"], screen="work-orders", dedupe=f"verify:{ticket_id}")
    return {"recorded": n}


@router.post("/tickets/{ticket_id}/close")
def close_ticket(ticket_id: str, c: Ctx = C):
    """Biomedical verification. Blocked until all four evidence items exist; the recorder cannot be the only control."""
    require_action(c.actor, "work_order_verify")
    t = _ticket(c, ticket_id)
    n = scalar(c.cur, "SELECT count(*) FROM cc_ticket_evidence WHERE ticket_id=%s", (ticket_id,))
    if n < 4:
        raise HTTPException(409, {"error": f"Closure is blocked: {n} of 4 evidence items are recorded."})
    rc = one(c.cur, "SELECT * FROM recall_cases WHERE device_id=%s AND status='In Progress' FOR UPDATE", (t["device_id"],))
    _to(c, t, "Closed", "Closed", ",completion_date_utc=NOW(),outcome='" + ("Recall inspection completed; device quarantined" if rc else "Device repaired and verified") + "'")
    c.cur.execute("UPDATE technician_master SET current_workload=GREATEST(0,current_workload-1) WHERE technician_id=%s", (t["assigned_technician_id"],))
    c.cur.execute("UPDATE device_alarms SET status='Resolved' WHERE ticket_id=%s", (ticket_id,))
    d = device(c.cur, t["device_id"])
    if rc:  # a recalled device stays out of use; closing the ticket does not release it
        c.cur.execute("UPDATE recall_cases SET status='Closed' WHERE recall_case_id=%s", (rc["recall_case_id"],))
        wf.set_device(c.cur, c.actor, d, "Offline", "QUARANTINE")
        audit(c.cur, c.actor, "recall_cases", rc["recall_case_id"], "RECALL_CLOSED", {"status": rc["status"]}, {"status": "Closed"})
    else:
        c.cur.execute("UPDATE medical_devices SET health_score=GREATEST(health_score,90),battery_percent=GREATEST(battery_percent,80),last_maintenance_date=CURRENT_DATE,next_maintenance_due=CURRENT_DATE+180 WHERE device_id=%s", (d["device_id"],))
        wf.set_device(c.cur, c.actor, d, "Operational", d["zone"] if d["assigned_patient_id"] else f"{d['location_unit']}:store")
    return {"status": "Closed", "device_status": "Offline, quarantined" if rc else "Operational"}


class CreateTicketBody(Body):
    device_id: str = Field(pattern=r"^DEV\d{6}$")
    technician_id: str | None = Field(None, pattern=r"^TEC\d{3}$")


@router.post("/tickets", status_code=201)
def create_ticket(body: CreateTicketBody, c: Ctx = C):
    """Preventive maintenance order. Refused while a patient depends on the device."""
    require_action(c.actor, "work_order_create")
    c.cur.execute("SELECT 1 FROM medical_devices WHERE device_id=%s FOR UPDATE", (body.device_id,))
    d = device(c.cur, body.device_id)
    assert_hospital(c.cur, c.actor, d["hospital_id"])
    if d["assigned_patient_id"]:
        raise HTTPException(409, {"error": "A patient is using this device. Start a device-failure workflow so a replacement is arranged first."})
    techs = technician_options(c.cur, d, 50)
    t = body.technician_id or (techs[0]["technician_id"] if techs else None)
    if t not in [x["technician_id"] for x in techs]:
        raise HTTPException(409, {"error": "No suitable technician is free."})
    r = wf.open_ticket(c.cur, c.actor, d, alarm_type="Preventive maintenance", severity="Medium", technician_id=t, note="Planned maintenance")
    wf.set_device(c.cur, c.actor, d, "Maintenance", "WORKSHOP")
    return r


@router.get("/recalls")
def recalls(c: Ctx = C):
    require_screen(c.actor, "service", "missions", "asset-health")
    r = rows(c.cur, """SELECT r.*,d.device_type,d.manufacturer dm,d.model dmodel,d.hospital_id,h.hospital_name,h.city,h.state,EXISTS(SELECT 1 FROM device_patient_assignment a WHERE a.device_id=d.device_id AND a.active_status) with_patient,
        (SELECT ticket_id FROM service_tickets t WHERE t.device_id=d.device_id AND LOWER(t.status) NOT IN ('closed','verified','resolved') LIMIT 1) ticket_id FROM recall_cases r JOIN medical_devices d USING (device_id) JOIN hospitals h ON h.hospital_id=d.hospital_id
        WHERE (%s::text IS NULL OR d.hospital_id=%s) ORDER BY (r.status='Closed'),(r.scenario_id='DEMO') DESC,CASE r.severity WHEN 'Critical' THEN 0 WHEN 'High' THEN 1 ELSE 2 END,r.recall_case_id""", (c.hospital, c.hospital))
    fw = one(c.cur, "SELECT * FROM firmware_campaigns ORDER BY selection_datetime_utc DESC LIMIT 1")
    ex = rows(c.cur, "SELECT f.*,d.device_type,h.hospital_name FROM firmware_execution f JOIN medical_devices d USING (device_id) JOIN hospitals h ON h.hospital_id=d.hospital_id WHERE campaign_id=%s ORDER BY outcome,execution_id", (fw["campaign_id"],)) if fw else []
    return {"rows": r, "campaign": fw, "executions": ex}


# ------------------------------------------------------------------ supply, shipments, procurement
@router.get("/supply")
def supply(c: Ctx = C):
    require_screen(c.actor, "supply", "procurement")
    return {"rows": rows(c.cur, "SELECT i.*,d.name,d.operational_status,(i.available_qty::float/i.reorder_threshold) cover FROM inventory i JOIN distribution_centers d USING (distribution_center_id) ORDER BY cover"),
            "patients_at_risk": rows(c.cur, "SELECT item_name,count(*) n,min(days_remaining) days FROM patient_supply_plan WHERE stockout_risk IN ('High','Critical') GROUP BY 1 ORDER BY 2 DESC LIMIT 10")}


@router.get("/shipments")
def shipments(c: Ctx = C, all: bool = False):
    require_screen(c.actor, "shipments")
    return {"rows": rows(c.cur, f"SELECT s.shipment_id,s.supply_category,s.item_description,s.quantity,s.unit_of_measure,s.priority,s.shipment_status,s.estimated_delivery_utc,s.tracking_number,s.scenario_id,h.hospital_id,h.hospital_name,h.city,h.state,d.name hub,d.distribution_center_id FROM logistics_shipments s JOIN hospitals h ON h.hospital_id=s.destination_hospital_id JOIN distribution_centers d USING (distribution_center_id) WHERE {OPEN_SHIPMENT} AND (%s OR s.estimated_delivery_utc>NOW()-INTERVAL '2 days') ORDER BY (s.shipment_status IN ('Delayed','Exception')) DESC,s.estimated_delivery_utc LIMIT 200", (all,)),
            "backlog": scalar(c.cur, f"SELECT count(*) FROM logistics_shipments s WHERE {OPEN_SHIPMENT} AND estimated_delivery_utc<=NOW()-INTERVAL '2 days'")}


@router.get("/shipments/{shipment_id}")
def shipment(shipment_id: str, c: Ctx = C):
    require_screen(c.actor, "shipments")
    s = one(c.cur, "SELECT s.*,h.hospital_name,h.city hcity,h.state hstate,d.name hub,d.latitude::float lat,d.longitude::float lon FROM logistics_shipments s JOIN hospitals h ON h.hospital_id=s.destination_hospital_id JOIN distribution_centers d USING (distribution_center_id) WHERE shipment_id=%s", (shipment_id,))
    if not s:
        raise HTTPException(404, {"error": "Shipment not found."})
    dest = city_point(s["hcity"], s["hstate"])
    hubs = [((float(h["latitude"]), float(h["longitude"])), h) for h in rows(c.cur, "SELECT d.*,i.available_qty FROM distribution_centers d LEFT JOIN inventory i ON i.distribution_center_id=d.distribution_center_id AND i.item_name=%s WHERE d.operational_status='Operational'", (s["supply_category"],))]
    trips = routes([(pt, dest) for pt, _ in hubs] + [((s["lat"], s["lon"]), dest)])
    alts = sorted(({"id": h["distribution_center_id"], "name": h["name"], "stock": h["available_qty"], **trips[(pt, dest)]} for pt, h in hubs), key=lambda x: x["km"])
    return {"shipment": s, "route": trips[((s["lat"], s["lon"]), dest)], "alternatives": alts, "events": rows(c.cur, "SELECT * FROM shipment_events WHERE shipment_id=%s ORDER BY event_datetime_utc", (shipment_id,)), "patients": scalar(c.cur, "SELECT count(*) FROM shipment_patient_allocation WHERE shipment_id=%s", (shipment_id,))}


class ShipmentBody(Body):
    status: Literal["In Transit", "Delayed", "Delivered"]


@router.post("/shipments/{shipment_id}/status")
def shipment_status(shipment_id: str, body: ShipmentBody, c: Ctx = C):
    require_action(c.actor, "shipment_update")
    s = one(c.cur, "SELECT * FROM logistics_shipments WHERE shipment_id=%s FOR UPDATE", (shipment_id,))
    if not s:
        raise HTTPException(404, {"error": "Shipment not found."})
    if s["shipment_status"] in ("Delivered", body.status):
        raise HTTPException(409, {"error": f"The shipment is already {s['shipment_status'].lower()}."})
    c.cur.execute("UPDATE logistics_shipments SET shipment_status=%s,actual_delivery_utc=CASE WHEN %s='Delivered' THEN NOW() END WHERE shipment_id=%s", (body.status, body.status, shipment_id))
    c.cur.execute("INSERT INTO shipment_events VALUES (%s,%s,%s,NOW(),%s,NULL)", (new_id("EVT"), shipment_id, body.status, actor_label(c.actor)))
    audit(c.cur, c.actor, "logistics_shipments", shipment_id, "SHIPMENT_STATUS", {"status": s["shipment_status"]}, {"status": body.status})
    return {"status": body.status}


SPEND_LIMIT = 25000


@router.get("/procurement")
def procurement(c: Ctx = C):
    require_screen(c.actor, "procurement")
    gates = load_policy()["approval_gates"]
    return {"rows": rows(c.cur, "SELECT r.*,d.name hub,i.available_qty,i.reorder_threshold,s.supplier_name FROM cc_requisitions r JOIN distribution_centers d USING (distribution_center_id) JOIN inventory i USING (inventory_id) LEFT JOIN suppliers s ON s.supplier_id=r.chosen_supplier_id ORDER BY (r.status IN ('received','declined')),r.created_at DESC LIMIT 60"),
            "stock": rows(c.cur, "SELECT i.*,d.name FROM inventory i JOIN distribution_centers d USING (distribution_center_id) ORDER BY available_qty::float/reorder_threshold LIMIT 12"), "can_need": c.role in gates["requisition_need"], "can_order": c.role in gates["requisition_order"], "spend_limit": SPEND_LIMIT}


@router.post("/procurement/scan")
def procurement_scan(c: Ctx = C):
    require_action(c.actor, "requisition_scan")
    made = []
    for i in rows(c.cur, "SELECT * FROM inventory i WHERE available_qty<=reorder_threshold AND NOT EXISTS (SELECT 1 FROM cc_requisitions r WHERE r.inventory_id=i.inventory_id AND r.status IN ('need_approval','order_approval','ordered'))"):
        rid = new_id("REQ")
        c.cur.execute("INSERT INTO cc_requisitions(requisition_id,inventory_id,distribution_center_id,item_name,quantity,status) VALUES (%s,%s,%s,%s,%s,'need_approval')", (rid, i["inventory_id"], i["distribution_center_id"], i["item_name"], max(1, round(i["reorder_threshold"] * 1.5) - i["available_qty"])))
        audit(c.cur, c.actor, "requisition", rid, "REQUISITION_RAISED", {}, {"inventory_id": i["inventory_id"], "available": i["available_qty"], "reorder": i["reorder_threshold"]})
        made.append(rid)
    return {"raised": len(made)}


def _quotes(cur, r) -> list[dict]:
    """Three illustrative quotes. Prices are synthetic and stable; the dataset has no price list."""
    base = 2 + sum(map(ord, r["item_name"])) % 11
    out = [{"supplier_id": s["supplier_id"], "supplier": s["supplier_name"], "unit_price": round(base * (1 + ((i * 7 + base) % 5) / 25), 2), "lead_days": 2 + (i * 3 + base) % 5, "synthetic": True}
           for i, s in enumerate(rows(cur, "SELECT * FROM suppliers WHERE status ILIKE 'active%%' OR status ILIKE 'approved%%' OR status ILIKE 'prefer%%' ORDER BY supplier_id LIMIT 3"))]
    return sorted(out, key=lambda q: (q["unit_price"], q["lead_days"]))


class ReqBody(Body):
    quantity: int | None = Field(None, ge=1, le=100000)
    supplier_id: str | None = Field(None, pattern=r"^SUP\d{3}$")
    reason: str = Field("", max_length=300)


@router.post("/requisitions/{rid}/{action}")
def requisition(rid: str, action: Literal["need", "order", "decline", "receive"], body: ReqBody, c: Ctx = C):
    r = one(c.cur, "SELECT * FROM cc_requisitions WHERE requisition_id=%s FOR UPDATE", (rid,))
    if not r:
        raise HTTPException(404, {"error": "Requisition not found."})
    gates, who = load_policy()["approval_gates"], actor_label(c.actor)
    expect = {"need": "need_approval", "order": "order_approval", "receive": "ordered"}.get(action)
    if action == "receive":
        require_action(c.actor, "requisition_receive")
    elif c.role not in gates["requisition_order" if action == "order" or r["status"] == "order_approval" else "requisition_need"]:
        raise HTTPException(403, {"error": "Your role is not authorised to make this decision."})
    if (expect and r["status"] != expect) or (action == "decline" and r["status"] not in ("need_approval", "order_approval")):
        raise HTTPException(409, {"error": f"This requisition is {r['status'].replace('_', ' ')}."})
    if action == "need":
        q = _quotes(c.cur, r)
        if not q:
            raise HTTPException(409, {"error": "No active supplier is available."})
        c.cur.execute("UPDATE cc_requisitions SET status='order_approval',quantity=%s,quotes=%s,need_approved_by=%s,need_approved_at=NOW() WHERE requisition_id=%s", (body.quantity or r["quantity"], wf.dumps(q), who, rid))
        notify(c.cur, "Logistics Manager", "medium", "Order approval needed", f"{r['item_name']} · {rid}", screen="procurement", dedupe=f"order:{rid}")
    elif action == "order":
        q = next((x for x in r["quotes"] if x["supplier_id"] == body.supplier_id), None)
        if not q:
            raise HTTPException(422, {"error": "Choose one of the quoted suppliers."})
        if q["unit_price"] * r["quantity"] > SPEND_LIMIT and c.role != "Healthcare Command Lead":
            raise HTTPException(403, {"error": f"Orders over ${SPEND_LIMIT:,} need the Healthcare Command Lead."})
        c.cur.execute("UPDATE cc_requisitions SET status='ordered',chosen_supplier_id=%s,unit_price=%s,po_number=%s,order_approved_by=%s,order_approved_at=NOW() WHERE requisition_id=%s", (q["supplier_id"], q["unit_price"], "PO-SIM-" + rid[-9:], who, rid))
    elif action == "receive":
        c.cur.execute("UPDATE inventory SET on_hand_qty=on_hand_qty+%s,available_qty=available_qty+%s WHERE inventory_id=%s", (r["quantity"], r["quantity"], r["inventory_id"]))
        c.cur.execute("UPDATE cc_requisitions SET status='received',received_by=%s,received_at=NOW() WHERE requisition_id=%s", (who, rid))
    else:
        c.cur.execute("UPDATE cc_requisitions SET status='declined' WHERE requisition_id=%s", (rid,))
    audit(c.cur, c.actor, "requisition", rid, f"REQUISITION_{action.upper()}", {"status": r["status"]}, body.model_dump(exclude_none=True))
    return one(c.cur, "SELECT * FROM cc_requisitions WHERE requisition_id=%s", (rid,))


# ------------------------------------------------------------------ gaps, forecast, what-if, analytics
@router.get("/gaps/{domain}")
def get_gaps(domain: Literal["care", "device"], c: Ctx = C):
    require_screen(c.actor, "care-gaps" if domain == "care" else "device-gaps")
    g = getattr(gp, domain)(c.cur, c.hospital)
    lv = {r["gap_code"]: r["level"] for r in rows(c.cur, "SELECT * FROM cc_gap_policies")}
    active = _active_runs(c)
    can, label = load_policy()["workflow_start"], {k: v["label"] for k, v in load_policy()["personas"].items()}
    for x in g:
        x["evidence"] = [{**e, "run_id": active.get(e["id"])} for e in x["evidence"]]
        x["level"] = lv.get(x["code"], "suggest")
        x["can_start"] = bool(x["start"] and c.role in can[x["start"]["workflow"]])
        x["owner_label"] = label.get(x["owner"], x["owner"])
        if c.role in LIMITED and domain == "care":
            x["evidence"] = []
    return {"rows": g, "readiness": gp.readiness(g), "can_set": c.role in load_policy()["actions"]["gap_policy"]}


class LevelBody(Body):
    level: Literal["suggest", "one_tap"]


@router.post("/gaps/{code}/level")
def set_gap_level(code: str, body: LevelBody, c: Ctx = C):
    require_action(c.actor, "gap_policy")
    if code == "all" and body.level == "suggest":
        c.cur.execute("UPDATE cc_gap_policies SET level='suggest',updated_by=%s,updated_at=NOW()", (actor_label(c.actor),))
    else:
        g = next((x for x in gp.care(c.cur, c.hospital) + gp.device(c.cur, c.hospital) if x["code"] == code), None)
        if not g:
            raise HTTPException(404, {"error": "Gap not found."})
        if not g["start"] and body.level == "one_tap":
            raise HTTPException(409, {"error": "This gap has no workflow to start."})
        c.cur.execute("INSERT INTO cc_gap_policies(gap_code,level,updated_by) VALUES (%s,%s,%s) ON CONFLICT (gap_code) DO UPDATE SET level=EXCLUDED.level,updated_by=EXCLUDED.updated_by,updated_at=NOW()", (code, body.level, actor_label(c.actor)))
    audit(c.cur, c.actor, "gap_policy", code, "GAP_LEVEL_SET", {}, {"level": body.level})
    return {"level": body.level}


@router.get("/forecast")
def forecast(c: Ctx = C):
    require_screen(c.actor, "forecast")
    h = c.hospital
    ds = devices(c.cur, "(%s::text IS NULL OR d.hospital_id=%s)", (h, h))
    today = utcnow().date()
    due = sorted((d for d in ds if d["next_maintenance_due"] <= today + timedelta(days=60)), key=lambda d: d["next_maintenance_due"])
    weeks = [{"label": f"Week {i + 1}", "value": sum(today + timedelta(days=7 * i) <= d["next_maintenance_due"] < today + timedelta(days=7 * (i + 1)) for d in ds)} for i in range(8)]
    pts = {r["acuity_level"]: r["n"] for r in rows(c.cur, "SELECT acuity_level,count(*) n FROM patients WHERE discharge_status<>'Discharged' AND (%s::text IS NULL OR hospital_id=%s) GROUP BY 1", (h, h))}
    # Placeholder rule: expected requests per patient in 24 h by recorded acuity.
    rate = {"Infusion Pump": {"Critical": .20, "High": .10, "Moderate": .03, "Low": .01}, "Patient Monitor": {"Critical": .25, "High": .12, "Moderate": .04, "Low": .01}, "Ventilator": {"Critical": .12, "High": .03, "Moderate": 0, "Low": 0}}
    demand = [{"type": t, "need": round(sum(pts.get(a, 0) * x for a, x in r.items()), 1), "spare": sum(d["device_type"] == t and d["available"] for d in ds)} for t, r in rate.items()]
    stock = rows(c.cur, "SELECT i.item_name,d.name,i.available_qty,i.reorder_threshold,round(i.available_qty/GREATEST(1,i.reorder_threshold/14.0)) days FROM inventory i JOIN distribution_centers d USING (distribution_center_id) ORDER BY i.available_qty::float/i.reorder_threshold LIMIT 8") if c.role == "Logistics Manager" else []
    return {"demand": demand, "weeks": weeks, "overdue": sum(d["next_maintenance_due"] < today for d in ds), "due": [_dev(d, False) for d in due[:30]], "stock": stock, "basis": "Rules, not a trained model. Demand uses placeholder request rates by recorded acuity; stock days assume the reorder point covers 14 days."}


class WhatIf(Body):
    absent_nurses: int = Field(0, ge=0, le=6)
    extra_critical: int = Field(0, ge=0, le=20)
    devices_down: int = Field(0, ge=0, le=10)
    hub_closed_hours: int = Field(0, ge=0, le=72)
    preset: Preset | None = None


@router.post("/whatif")
def whatif(body: WhatIf, c: Ctx = C):
    """Pure calculation. Reads live records and writes nothing."""
    require_screen(c.actor, "whatif")
    h = c.hospital or "HOSP0034"
    n = rows(c.cur, "SELECT current_patient_load l,patient_assignment_capacity cap FROM nurses WHERE hospital_id=%s AND employment_status='Active' ORDER BY current_patient_load DESC", (h,))
    ds = devices(c.cur, "d.hospital_id=%s AND d.device_type IN ('Infusion Pump','Patient Monitor','Ventilator')", (h,))
    vis = ag.visits_in_window(c.cur, h, 48)
    late = scalar(c.cur, f"SELECT count(*) FROM logistics_shipments s WHERE {OPEN_SHIPMENT} AND destination_hospital_id=%s AND estimated_delivery_utc BETWEEN NOW() AND NOW()+INTERVAL '72 hours'", (h,))
    away, stay = n[:body.absent_nurses], n[body.absent_nurses:]
    moved = sum(x["l"] for x in away) + body.extra_critical
    free0, free1 = sum(max(0, x["cap"] - x["l"]) for x in n), sum(max(0, x["cap"] - x["l"]) for x in stay)
    spare0 = sum(d["available"] for d in ds)
    spare1 = max(0, spare0 - body.devices_down)
    risk = 0
    if body.preset:
        risk = len(vis) if weather.assess(weather.PRESETS[body.preset][1])["level"] != "go" else 0
    ship = scalar(c.cur, f"SELECT count(*) FROM logistics_shipments s WHERE {OPEN_SHIPMENT} AND destination_hospital_id=%s AND estimated_delivery_utc BETWEEN NOW() AND NOW()+make_interval(hours=>%s)", (h, body.hub_closed_hours)) if body.hub_closed_hours else 0
    uncovered = max(0, moved - free1)
    short = max(0, body.extra_critical - spare1)
    score = lambda u, s, w, d: max(0, 100 - min(40, u * 3) - min(25, s * 6) - min(20, w * 2) - min(15, d * 5))  # noqa: E731
    impacts = [{"label": "Free nurse capacity, patients", "before": free0, "after": max(0, free1 - moved)}, {"label": "Patients without a nurse", "before": 0, "after": uncovered}, {"label": "Spare pumps, monitors and ventilators", "before": spare0, "after": spare1},
               {"label": "Home visits exposed to weather", "before": 0, "after": risk}, {"label": "Deliveries delayed", "before": 0, "after": ship}]
    advice = [t for ok, t in ((uncovered, f"Arrange cover for {uncovered} patient(s): H6 proposes, the Head Nurse approves."), (short, f"Borrow {short} device(s) from the nearest hospital: S3 and M5 propose, Biomedical approves."),
                              (risk, f"Review {risk} home visit(s): S4 proposes, the coordinator approves."), (ship, f"Use another hub for {ship} shipment(s): S2 and S3 propose, Logistics approves.")) if ok]
    return {"hospital_id": h, "before": score(0, 0, 0, 0), "after": score(uncovered, short, risk, ship), "impacts": impacts, "advice": advice or ["No action is needed for this scenario."], "inbound": late, "note": "A planning aid built from simple rules. Nothing here changes live records."}


@router.get("/analytics")
def analytics(c: Ctx = C):
    require_screen(c.actor, "analytics")
    h = c.hospital
    H = (h, h)
    weeks = rows(c.cur, "SELECT to_char(date_trunc('week',scheduled_datetime_utc),'DD Mon') w,date_trunc('week',scheduled_datetime_utc) k,count(*) FILTER (WHERE session_status='Completed') done,count(*) FILTER (WHERE session_status='Missed') missed FROM therapy_sessions s JOIN patients p USING (patient_id) WHERE s.scheduled_datetime_utc<NOW() AND (%s::text IS NULL OR p.hospital_id=%s) GROUP BY 1,2 ORDER BY 2", H)
    dev = rows(c.cur, "SELECT device_type,count(*) n,count(*) FILTER (WHERE operational_status='Operational') ok,round(avg(health_score),1)::float health FROM medical_devices WHERE (%s::text IS NULL OR hospital_id=%s) GROUP BY 1 ORDER BY 1", H)
    flow = rows(c.cur, "SELECT workflow,count(*) n,count(*) FILTER (WHERE status='completed') done,round(avg(EXTRACT(EPOCH FROM updated_at-created_at)/60) FILTER (WHERE status='completed'),1)::float mins FROM cc_workflow_runs WHERE (%s::text IS NULL OR hospital_id=%s) GROUP BY 1", H)
    dec = one(c.cur, "SELECT count(*) FILTER (WHERE status='approved') ok,count(*) FILTER (WHERE status='rejected') no,round(avg(EXTRACT(EPOCH FROM decided_at-requested_at)/60),1)::float mins FROM cc_approvals WHERE (%s::text IS NULL OR hospital_id=%s)", H)
    ship = rows(c.cur, "SELECT shipment_status,count(*) n FROM logistics_shipments WHERE (%s::text IS NULL OR destination_hospital_id=%s) GROUP BY 1 ORDER BY 2 DESC", H)
    return {"sessions": weeks, "devices": dev, "workflows": [{**f, "name": wf.NAMES[f["workflow"]]} for f in flow], "decisions": dec, "shipments": ship, "scope": "This hospital" if h else "All hospitals"}


# ------------------------------------------------------------------ workforce, handover, escalations
@router.get("/workforce")
def workforce(c: Ctx = C, hospital_id: str | None = Query(None, pattern=r"^HOSP\d{4}$")):
    require_screen(c.actor, "workforce")
    if hospital_id:
        assert_hospital(c.cur, c.actor, hospital_id)
    h = c.hospital or hospital_id
    H = (h, h)
    nurses = rows(c.cur, """SELECT n.nurse_id,n.full_name,n.specialty,n.department,n.shift,n.employment_status,n.current_patient_load,n.patient_assignment_capacity,n.hospital_id,h.hospital_name,
        COALESCE(a.done,0) done_30d,COALESCE(a.missed,0) missed_30d FROM nurses n JOIN hospitals h USING (hospital_id)
        LEFT JOIN (SELECT p.assigned_nurse_id nurse_id,count(*) FILTER (WHERE s.session_status='Completed') done,count(*) FILTER (WHERE s.session_status='Missed') missed
                   FROM therapy_sessions s JOIN patients p USING (patient_id) WHERE s.scheduled_datetime_utc BETWEEN NOW()-INTERVAL '30 days' AND NOW() AND p.discharge_status<>'Discharged' GROUP BY 1) a USING (nurse_id)
        WHERE (%s::text IS NULL OR n.hospital_id=%s) ORDER BY n.current_patient_load::float/n.patient_assignment_capacity DESC,n.nurse_id""", H)
    return {"rows": nurses, "scope": h and one(c.cur, "SELECT hospital_name FROM hospitals WHERE hospital_id=%s", (h,))["hospital_name"] or "All hospitals",
            "hospitals": [] if c.hospital else rows(c.cur, "SELECT hospital_id,hospital_name FROM hospitals ORDER BY hospital_name"),
            "patients": [{**p, "name": person(c.actor, p)} for p in rows(c.cur, "SELECT patient_id,first_name,last_name,acuity_level,assigned_nurse_id,hospital_id FROM patients WHERE (%s::text IS NULL OR hospital_id=%s) AND discharge_status<>'Discharged' ORDER BY patient_id", H)]}


@router.get("/handover")
def handover(c: Ctx = C):
    require_screen(c.actor, "handover")
    pts = _priority(c)
    w, p = patient_filter(c.cur, c.actor, "n")
    where = f"(n.patient_id IS NULL AND (%s::text IS NULL OR n.hospital_id=%s)) OR ({w})"
    return {"patients": pts[:12], "notes": rows(c.cur, f"SELECT n.* FROM cc_handover_notes n WHERE {where} ORDER BY created_at DESC LIMIT 40", [c.hospital, c.hospital, *p]),
            "decisions": [{"title": a["title"], "run_title": a["run_title"], "run_id": a["run_id"]} for a in _approvals(c)],
            "events": rows(c.cur, f"SELECT w.run_id,w.title,w.status,w.updated_at FROM cc_workflow_runs w WHERE {_run_scope(c)[0]} AND w.updated_at>NOW()-INTERVAL '12 hours' ORDER BY updated_at DESC LIMIT 15", _run_scope(c)[1])}


class NoteBody(Body):
    body: str = Field(min_length=3, max_length=1000)
    patient_id: str | None = Field(None, pattern=r"^PAT\d{6}$")


@router.post("/handover", status_code=201)
def add_note(body: NoteBody, c: Ctx = C):
    require_action(c.actor, "handover_write")
    if body.patient_id:
        assert_patient(c.cur, c.actor, body.patient_id)
    c.cur.execute("INSERT INTO cc_handover_notes(hospital_id,patient_id,body,author) VALUES (%s,%s,%s,%s) RETURNING note_id", (c.hospital or (body.patient_id and scalar(c.cur, "SELECT hospital_id FROM patients WHERE patient_id=%s", (body.patient_id,))) or HOME_HOSPITAL, body.patient_id, body.body, actor_label(c.actor)))
    n = c.cur.fetchone()["note_id"]
    audit(c.cur, c.actor, "handover_note", n, "HANDOVER_NOTE_ADDED", {}, {"patient_id": body.patient_id})
    return {"note_id": n}


@router.post("/handover/{note_id}/acknowledge")
def ack_note(note_id: int, c: Ctx = C):
    require_action(c.actor, "handover_write")
    n = one(c.cur, "SELECT * FROM cc_handover_notes WHERE note_id=%s FOR UPDATE", (note_id,))
    if not n or (c.hospital and n["hospital_id"] != c.hospital):
        raise HTTPException(404, {"error": "Note not found."})
    if n["patient_id"]:
        assert_patient(c.cur, c.actor, n["patient_id"])
    if n["acknowledged_at"]:
        raise HTTPException(409, {"error": "This note is already acknowledged."})
    c.cur.execute("UPDATE cc_handover_notes SET acknowledged_by=%s,acknowledged_at=NOW() WHERE note_id=%s", (actor_label(c.actor), note_id))
    audit(c.cur, c.actor, "handover_note", note_id, "HANDOVER_NOTE_ACKNOWLEDGED")
    return {"status": "acknowledged"}


@router.get("/escalations")
def escalations(c: Ctx = C):
    require_screen(c.actor, "escalations")
    label = {r: p["label"] for r, p in load_policy()["personas"].items()}
    ap = rows(c.cur, "SELECT a.approval_id,a.gate,a.title,a.requested_at,a.run_id,w.title run_title,h.hospital_name FROM cc_approvals a JOIN cc_workflow_runs w USING (run_id) LEFT JOIN hospitals h ON h.hospital_id=a.hospital_id WHERE a.status='pending' ORDER BY requested_at LIMIT 50")
    for a in ap:
        a["owner"] = " or ".join(label[r] for r in load_policy()["approval_gates"][a["gate"]])
    return {"approvals": ap, "tickets": [{k: t[k] for k in ("ticket_id", "device_id", "device_type", "hospital_name", "sla_state", "minutes_left", "status", "technician_name")} for t in _tickets(c) if t["sla_state"] in ("breached", "at_risk")],
            "failed": rows(c.cur, "SELECT run_id,title,error,updated_at,started_role FROM cc_workflow_runs WHERE status='failed' ORDER BY updated_at DESC LIMIT 20"),
            "risks": rows(c.cur, "SELECT r.risk_id,r.risk_type,r.severity,r.status,r.identified_datetime_utc,h.hospital_name FROM risk_register r JOIN hospitals h USING (hospital_id) WHERE r.status='Open' ORDER BY CASE severity WHEN 'Critical' THEN 0 WHEN 'High' THEN 1 WHEN 'Medium' THEN 2 ELSE 3 END,identified_datetime_utc DESC LIMIT 40"),
            "alerts": rows(c.cur, "SELECT a.alert_id,a.title,a.severity,a.alert_status,a.response_action,a.end_datetime_utc,h.hospital_name FROM resilience_alerts a JOIN hospitals h USING (hospital_id) WHERE alert_status IN ('Active','Escalated') AND end_datetime_utc>NOW() ORDER BY start_datetime_utc DESC LIMIT 20")}


@router.post("/risks/{risk_id}/monitor")
def accept_risk(risk_id: str, body: NoteBody, c: Ctx = C):
    require_action(c.actor, "risk_accept")
    r = one(c.cur, "SELECT * FROM risk_register WHERE risk_id=%s FOR UPDATE", (risk_id,))
    if not r or r["status"] != "Open":
        raise HTTPException(409, {"error": "This risk is not open."})
    c.cur.execute("UPDATE risk_register SET status='Monitoring' WHERE risk_id=%s", (risk_id,))
    audit(c.cur, c.actor, "risk_register", risk_id, "RISK_MOVED_TO_MONITORING", {"status": "Open"}, {"status": "Monitoring", "reason": body.body})
    return {"status": "Monitoring"}


# ------------------------------------------------------------------ audit and compliance
def _audit_rows(c: Ctx, q: str, limit: int) -> list[dict]:
    like = f"%{q.replace('%', '').replace('_', '')}%"
    base = "SELECT a.audit_id,a.event_datetime_utc,a.entity_type,a.entity_id,a.action,a.performed_by,a.scenario_id FROM audit_log a WHERE (a.action ILIKE %s OR a.entity_id ILIKE %s OR a.performed_by ILIKE %s OR a.entity_type ILIKE %s)"
    params: list = [like] * 4
    if c.role not in ("Administrator", "Healthcare Command Lead"):  # own actions, plus everything done in workflows this person can see
        w, p = _run_scope(c)
        base += f" AND (a.performed_by LIKE %s OR a.entity_id IN (SELECT w.run_id FROM cc_workflow_runs w WHERE {w}) OR a.entity_id IN (SELECT ap.approval_id FROM cc_approvals ap JOIN cc_workflow_runs w USING (run_id) WHERE {w}))"
        params += [actor_label(c.actor) + "%", *p, *p]
    return rows(c.cur, base + " ORDER BY a.event_datetime_utc DESC LIMIT %s", [*params, limit])


@router.get("/audit")
def audit_trail(c: Ctx = C, q: str = Query("", max_length=60)):
    require_screen(c.actor, "audit")
    return {"rows": _audit_rows(c, q, 200)}


@router.get("/audit/export")
def audit_export(c: Ctx = C):
    require_screen(c.actor, "audit")
    r = _audit_rows(c, "", 5000)
    audit(c.cur, c.actor, "audit_log", "export", "AUDIT_EXPORTED", {}, {"rows": len(r)})
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["time_utc", "action", "entity_type", "entity_id", "performed_by", "source"])
    safe = lambda v: ("'" + v) if v[:1] in "=+-@\t\r" else v  # noqa: E731  spreadsheet formula injection
    for x in r:
        w.writerow([x["event_datetime_utc"].isoformat()] + [safe(str(x[k])) for k in ("action", "entity_type", "entity_id", "performed_by", "scenario_id")])
    return Response(buf.getvalue(), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=care-compass-audit.csv"})


@router.get("/compliance")
def compliance(c: Ctx = C):
    require_screen(c.actor, "compliance")
    q = lambda s: scalar(c.cur, s)  # noqa: E731
    total, anon = q("SELECT count(*) FROM audit_log"), q("SELECT count(*) FROM audit_log WHERE COALESCE(TRIM(performed_by),'')=''")
    dec, bad = q("SELECT count(*) FROM cc_approvals WHERE status<>'pending'"), q("SELECT count(*) FROM cc_approvals WHERE status<>'pending' AND decided_by IS NULL")
    gates = load_policy()["approval_gates"]
    wrong = sum(1 for a in rows(c.cur, "SELECT gate,decided_role FROM cc_approvals WHERE status<>'pending'") if a["decided_role"] not in gates[a["gate"]])
    noev = q("SELECT count(*) FROM service_tickets t WHERE t.ticket_id LIKE 'TKT-%' AND t.status='Closed' AND (SELECT count(*) FROM cc_ticket_evidence e WHERE e.ticket_id=t.ticket_id)<4")
    norec = q("SELECT count(*) FROM cc_workflow_runs w WHERE status='completed' AND NOT EXISTS (SELECT 1 FROM audit_log a WHERE a.entity_id=w.run_id AND a.action='WORKFLOW_COMPLETED')")
    dup = q("SELECT count(*) FROM (SELECT device_id FROM device_patient_assignment WHERE active_status GROUP BY 1 HAVING count(*)>1) x")
    dis = q("SELECT count(*) FROM device_patient_assignment a JOIN patients p USING (patient_id) WHERE a.active_status AND p.discharge_status='Discharged'")
    rec = q("SELECT count(*) FROM recall_cases r JOIN device_patient_assignment a ON a.device_id=r.device_id AND a.active_status WHERE r.status<>'Closed'")
    lab = q("SELECT count(*) FROM recall_cases r JOIN medical_devices d USING (device_id) WHERE (r.manufacturer,r.model)<>(d.manufacturer,d.model)")
    real = q("SELECT count(*) FROM patients WHERE NOT synthetic_record")
    ck = [("Every audit record names an actor", not anon, f"{total} records, {anon} without an actor", None), ("Every decision names a person", not bad, f"{dec} decisions, {bad} without a name", None),
          ("Every decision was made by an authorised role", not wrong, f"{wrong} by another role", None), ("Completed workflows have an audit record", not norec, f"{norec} missing", "audit"),
          ("Work orders close only with full evidence", not noev, f"{noev} closed without it", "work-orders"), ("No device is linked to two patients", not dup, f"{dup} duplicates", None),
          ("No recalled device is with a patient", not rec, f"{rec} still in use", "device-gaps"), ("No device is linked to a discharged patient", not dis, f"{dis} stale links in the source data", "device-gaps"),
          ("Recall labels match device records", not lab, f"{lab} mismatched", None), ("All patient records are synthetic", not real, f"{real} not marked synthetic", None)]
    return {"checks": [{"label": a, "ok": bool(b), "evidence": e, "screen": s} for a, b, e, s in ck], "score": round(100 * sum(bool(x[1]) for x in ck) / len(ck)),
            "access": rows(c.cur, "SELECT performed_by,entity_id,event_datetime_utc FROM audit_log WHERE action='PATIENT_VIEWED' ORDER BY event_datetime_utc DESC LIMIT 12") if c.role == "Administrator" else [], "note": "Automated checks on this database. Not an accreditation, certification or legal opinion."}


@router.get("/hospitals")
def hospitals(c: Ctx = C):
    return {"rows": rows(c.cur, "SELECT hospital_id,hospital_name,city,state FROM hospitals WHERE (%s::text IS NULL OR hospital_id=%s) ORDER BY hospital_name", (c.hospital, c.hospital))}
