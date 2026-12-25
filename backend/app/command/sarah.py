"""Sarah: the conversational coordinator for the care agents H1-H6.

Sarah owns no clinical or operational logic. She reads a request, decides which care agents it needs, runs those agents
through the same functions, authorisation and records as an on-demand run (app.command.agents, api.record_agent_step),
hands context from one agent to the next, and reports what each agent found. Writes happen only through the existing
workflows and their approval gates, which Sarah offers but never bypasses.

Routing is deterministic first. Gemini is asked to choose agents only when no rule matches, and it may choose only from
the care agents the person's role is allowed to use. Each agent's own Gemini reasoning is the agent's existing reasoning
task (ai.reason) and is labelled with its real status.
"""
from __future__ import annotations

import json
import logging
import re
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed

from fastapi import APIRouter, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import StreamingResponse
from psycopg.rows import dict_row
from pydantic import BaseModel, ConfigDict, Field

from app.auth import get_actor
from app.command import agents as ag, ai
from app.command.agents import AGENTS, Params
from app.command.core import assert_nurse, assert_patient, audit, one, person, role_of, rows, scalar, scope_hospital
from app.database import get_db_pool
from app.permissions import load_policy, require_capability

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/command/sarah", tags=["Sarah"])

CARE = ("H1", "H2", "H3", "H4", "H5", "H6")
# Keyword rules per agent, checked against the lower-cased request.
RULES = {
    "H1": r"\brisk|assess|priorit|acuity|deteriorat|danger|signal",
    "H2": r"adheren|missed|missing|session|therap|attend|skipp|no.show",
    "H3": r"device|equipment|alarm|battery|pump|monitor|ventilator|home kit",
    "H4": r"eligib|qualif|criteria|allowed to|can (she|he|they|the patient) (start|receive|have)",
    "H5": r"next (step|action)|what should|action plan|coordinat|recommend|what (do|can) (i|we) do",
    "H6": r"nurse|assign|match|schedul|staff|cover|roster|visit",
}
FULL = r"full (care )?review|complete review|everything|all (the )?(care )?agents|overall|whole picture|h1.{0,4}h6|current (status|stage)|status of|what stage|progress of"
# Run order: H2 first so a hospital-wide H2 can hand a patient to the others; H5 last because it consolidates.
ORDER = ("H2", "H3", "H1", "H4", "H6", "H5")
PATIENT_ONLY = {a for a in CARE if ag.REQUIRED.get(a) == "patient_id"}
PAT = re.compile(r"\bPAT\d{6}\b", re.I)
NUR = re.compile(r"\bNUR\d{4,6}\b", re.I)
# Oversight of nurses rather than finding one: the caseload agents look across the nurses' patients.
OVERSIGHT = r"caseload|workload|activit|(my|all|each|every|the) nurses|nurses'|nursing team|\bteam\b|monitor (the )?nurse"
MATCHING = r"match|assign|schedul|cover|roster|find (a |another )?nurse|nurse for|replace|change (the )?nurse"
CASELOAD = ("H2", "H3", "H1")  # adherence and devices across the caseload, then the risk of the patient H2 ranks first


class Ask(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    text: str = Field(min_length=2, max_length=600)
    patient_id: str | None = Field(None, pattern=r"^PAT\d{6}$")
    nurse_id: str | None = Field(None, pattern=r"^NUR\d{4,6}$")


class Run(Ask):
    agents: list[str] = Field(min_length=1, max_length=6)


def _allowed(actor: dict) -> list[str]:
    require_capability(actor, "command_center", "Your role does not have access to the command platform.")
    mine = [a for a in CARE if a in load_policy()["agents"].get(role_of(actor), [])]
    if not mine:
        raise HTTPException(403, {"error": "Sarah coordinates the care agents H1 to H6, and your role does not use them. Copilot can answer operational questions."})
    return mine


def _patient(body: Ask) -> str | None:
    m = body.patient_id or ((x := PAT.search(body.text)) and x[0])
    return m.upper() if m else None


def _nurse(body: Ask) -> str | None:
    m = body.nurse_id or ((x := NUR.search(body.text)) and x[0])
    return m.upper() if m else None


def _route(text: str, allowed: list[str], nurse: str | None = None, patient: str | None = None) -> dict:
    """Which agents the request needs. Rules first; Gemini only when no rule matches."""
    q = text.lower()
    if re.search(FULL, q):
        return {"method": "rules", "agents": list(CARE), "why": "You asked for a full review, so every care agent runs."}
    if patient:
        return {"method": "rules", "agents": list(CARE), "why": f"You named patient {patient}, so every care agent checks the patient and Sarah reports the current status."}
    hits = [a for a in CARE if re.search(RULES[a], q)]
    if (nurse or re.search(OVERSIGHT, q)) and not re.search(MATCHING, q):
        # About a nurse's or the nurses' work, not about finding a nurse: H6 is not needed.
        hits = [a for a in hits if a != "H6"]
        if not hits or nurse:
            hits = list(dict.fromkeys([*CASELOAD, *hits]))
            who = f"nurse {nurse}'s caseload" if nurse else "the nurses' caseloads"
            return {"method": "rules", "agents": hits, "why": f"A question about {who}: H2 and H3 look across those patients, and the agents that need one patient take the patient H2 ranks first."}
    if hits:
        return {"method": "rules", "agents": hits, "why": "Matched by Sarah's routing rules: " + ", ".join(f"{a} {AGENTS[a].name}" for a in hits) + "."}
    if not ai.configured():
        return {"method": "none", "agents": [], "why": "No routing rule matched, and Gemini is not configured to interpret the request."}
    ev = ag.E()
    ev.add("Request", text[:200], "request")
    options = [ag.option(a, AGENTS[a].name, AGENTS[a].responsibility + ("" if a in allowed else " Not available to this role.")) for a in CARE]
    r = ai.reason("SARAH", "Choose which care agents a request needs.", {"evidence": ev.items, "options": options, "findings": [], "missing": [], "recommendations": []},
                  brief="Rank only the agents that this request needs, most relevant first. Leave out agents the request does not need.", tier="light")
    if r.get("status") != "available":
        return {"method": "none", "agents": [], "why": f"No routing rule matched, and Gemini could not interpret the request ({r.get('message', 'unavailable')})."}
    picked = [o["option_id"] for o in r.get("ranked_options", [])][:3]
    return {"method": "gemini", "agents": picked, "why": r.get("summary") or "Chosen by Gemini.", "model": r.get("model")}


def _plan(actor: dict, body: Ask) -> dict:
    allowed = _allowed(actor)
    route = _route(body.text, allowed, _nurse(body), _patient(body))
    return {"patient_id": _patient(body), "nurse_id": _nurse(body), "route": route, "allowed": allowed,
            "agents": [{"id": a, "name": AGENTS[a].name, "permitted": a in allowed} for a in ORDER if a in route["agents"]]}


@router.post("/plan")
def plan(body: Ask, request: Request):
    """Step 1: show the person which agents Sarah will ask, before anything runs."""
    return _plan(get_actor(request), body)


def _missed_session(cur, patient_id: str) -> dict | None:
    return one(cur, """SELECT s.session_id,s.scheduled_datetime_utc FROM therapy_sessions s WHERE s.patient_id=%s AND s.session_status='Missed'
        AND NOT EXISTS (SELECT 1 FROM cc_workflow_runs w WHERE w.workflow='MISSED_THERAPY' AND w.subject_id=s.session_id AND w.status IN ('running','awaiting_approval','completed'))
        ORDER BY s.scheduled_datetime_utc DESC LIMIT 1""", (patient_id,))


def _error(exc: HTTPException) -> str:
    d = exc.detail
    return d.get("error", str(d)) if isinstance(d, dict) else str(d)


STAGES = ("In care", "Care plan", "Therapy", "Recovery and follow-up", "Discharged")


def _status(cur, actor: dict, pid: str, outs: dict) -> dict:
    """Where the patient is now, from the patient's records and what the agents found. Deterministic; no model is used."""
    from app.command.workflows import NAMES, run_filter
    pt = one(cur, """SELECT p.*,h.hospital_name,n.full_name nurse_name,n.employment_status nurse_status FROM patients p JOIN hospitals h USING (hospital_id)
                     LEFT JOIN nurses n ON n.nurse_id=p.assigned_nurse_id WHERE p.patient_id=%s""", (pid,))
    ep = one(cur, "SELECT * FROM therapy_episodes WHERE patient_id=%s ORDER BY (status='Active') DESC,start_datetime_utc DESC LIMIT 1", (pid,))
    s = one(cur, """SELECT count(*) FILTER (WHERE session_status='Completed') done,count(*) FILTER (WHERE session_status='Missed') missed,
          max(scheduled_datetime_utc) FILTER (WHERE session_status IN ('Completed','Missed')) last_at,
          (array_agg(session_status ORDER BY scheduled_datetime_utc DESC) FILTER (WHERE session_status IN ('Completed','Missed')))[1] last_status,
          min(scheduled_datetime_utc) FILTER (WHERE session_status='Scheduled' AND scheduled_datetime_utc>=NOW()) next_at,
          (array_agg(delivery_mode ORDER BY scheduled_datetime_utc) FILTER (WHERE session_status='Scheduled' AND scheduled_datetime_utc>=NOW()))[1] next_mode
          FROM therapy_sessions WHERE patient_id=%s""", (pid,))
    where, params = run_filter(cur, actor)
    runs = rows(cur, f"""SELECT w.run_id,w.workflow,w.title,w.status,w.updated_at,a.title waiting,a.gate FROM cc_workflow_runs w
          LEFT JOIN LATERAL (SELECT title,gate FROM cc_approvals a WHERE a.run_id=w.run_id AND a.status='pending' ORDER BY requested_at LIMIT 1) a ON TRUE
          WHERE w.patient_id=%s AND {where} ORDER BY (w.status IN ('running','awaiting_approval')) DESC,w.updated_at DESC LIMIT 3""", [pid, *params])
    cases = scalar(cur, "SELECT count(*) FROM intervention_cases WHERE patient_id=%s AND status IN ('Open','Assigned')", (pid,))
    missed = _missed_session(cur, pid)
    data = {a: o[0] for a, o in outs.items()}
    devices = (data.get("H3") or {}).get("data", {}).get("devices") or []
    priority = (data.get("H1") or {}).get("data", {}).get("priority")
    due = s["done"] + s["missed"]
    rate = round(100 * s["done"] / due) if due else None
    live = next((r for r in runs if r["status"] in ("running", "awaiting_approval")), None)
    gates = load_policy()["approval_gates"]
    active = bool(ep and ep["status"] == "Active")
    if pt["discharge_status"] == "Discharged":
        at, label, detail, tone = 5, "Discharged", "The patient is recorded as discharged; no care action is open.", "grey"
    elif live:
        who = ", ".join(gates.get(live["gate"], [])) if live["gate"] else ""
        at, tone = 4, "amber"
        label = f"{NAMES.get(live['workflow'], live['workflow'])} in progress"
        detail = f"{live['title']}: waiting for {live['waiting'].lower()}" + (f" ({who})." if who else ".") if live["waiting"] else f"{live['title']}: the workflow is running."
    elif missed:
        at, label, tone = 4, "Needs recovery", "red"
        detail = f"Session {missed['session_id']} on {missed['scheduled_datetime_utc']:%d %b %Y} was missed and no recovery has been started."
    elif devices:
        at, label, detail, tone = 3, "Therapy at risk", f"Device {devices[0]} needs attention before the next session.", "red"
    elif active and due:
        at, label, tone = 3, "In therapy", "teal"
        detail = f"{s['done']} of {due} due sessions completed ({rate}%)." + (f" Next: {s['next_mode'].lower()} on {s['next_at']:%d %b %H:%M} UTC." if s["next_at"] else " No further session is booked.")
    elif active:
        at, label, detail, tone = 2, "Care plan active", "The therapy plan is active and no session has fallen due yet.", "blue"
    elif ep:
        at, label, detail, tone = 4, "Follow-up", f"The therapy episode is {ep['status'].lower()}; the patient is still {pt['discharge_status'].lower()}.", "blue"
    else:
        at, label, detail, tone = 1, "In care, no care plan", "No therapy episode is recorded for this patient.", "amber"
    facts = [
        ("Care status", f"{pt['discharge_status']} · {pt['encounter_type']} · acuity {pt['acuity_level']}"),
        ("Hospital", pt["hospital_name"]),
        ("Nurse", f"{pt['nurse_name']} ({pt['assigned_nurse_id']}), {pt['nurse_status'].lower()}" if pt["nurse_name"] else "None assigned"),
        ("Care plan", f"{ep['therapy_type']} · {ep['care_plan_tier']} · {ep['status'].lower()}, planned end {ep['planned_end_datetime_utc']:%d %b %Y}" if ep else "None"),
        ("Sessions", f"{s['done']} completed, {s['missed']} missed" + (f" · adherence {rate}%" if rate is not None else "")),
        ("Last session", f"{s['last_at']:%d %b %Y}, {s['last_status'].lower()}" if s["last_at"] else "None yet"),
        ("Next session", f"{s['next_at']:%d %b %Y %H:%M} UTC, {s['next_mode'].lower()}" if s["next_at"] else "None booked"),
        ("Risk priority", f"{priority} (H1)" if priority else "Not assessed"),
        ("Eligibility", (data.get("H4") or {}).get("summary") or "Not checked"),
        ("Home devices", (data.get("H3") or {}).get("summary") or "Not checked"),
        ("Open interventions", cases),
    ] + [("Workflow", f"{r['title']}: {r['status'].replace('_', ' ')}") for r in runs[:2]]
    h5 = data.get("H5") or {}
    links = [{"label": "Open patient record", "screens": ["patients", "care-plans"], "params": {"patient": pid}}]
    for r in runs[:2]:
        links.append({"label": f"Open workflow: {r['title']}", "screens": ["workflows"], "params": {"run": r["run_id"]}})
    return {"patient_id": pid, "name": person(actor, pt), "stages": list(STAGES), "at": at, "label": label, "detail": detail, "tone": tone,
            "facts": [{"label": k, "value": v} for k, v in facts], "next_action": (h5.get("recommendations") or [None])[0], "links": links,
            "basis": "Built by rules from the patient's records and the agents' results."}


class _Prep:
    def __init__(self, actor, body: Run):
        self.actor, self.body = actor, body
        self.allowed = _allowed(actor)
        self.asked = [a for a in ORDER if a in {x.upper() for x in body.agents}]
        if not self.asked or any(x.upper() not in CARE for x in body.agents):
            raise HTTPException(422, {"error": "Sarah runs only the care agents H1 to H6."})
        self.patient, self.nurse_id, self.nurse = _patient(body), _nurse(body), None
        if self.nurse_id and not self.patient:
            with get_db_pool().connection() as conn, conn.cursor(row_factory=dict_row) as cur:
                self.nurse = assert_nurse(cur, actor, self.nurse_id)


def _events(prep: _Prep):
    """Run the chosen care agents in order, pass context between them and report each step as it happens.

    Yields {"event": "step" | "handoff" | "result", ...}. The last event is the result.
    """
    from app.command.api import record_agent_step
    actor, allowed, patient, nurse = prep.actor, prep.allowed, prep.patient, prep.nurse_id
    request_id, t_all = f"SARAH-{uuid.uuid4().hex[:10].upper()}", time.time()
    steps, handoffs, outs, approval, status = {}, [], {}, None, None
    for a in prep.asked:
        if a not in allowed:
            steps[a] = {"status": "not_permitted", "message": f"{a} {AGENTS[a].name} is not available to your role."}
            yield {"event": "step", "id": a, **steps[a]}
    runnable = [a for a in prep.asked if a in allowed]

    def handoff(h):
        handoffs.append(h)
        return {"event": "handoff", **h}

    def checked(a):
        data = outs[a][0]
        return {"event": "step", "id": a, "status": "reasoning" if AGENTS[a].reasoning and data["evidence"] else "checked", "summary": data["summary"]}

    with get_db_pool().connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        hospital = scope_hospital(cur, actor)
        if prep.nurse:
            n = prep.nurse
            yield handoff({"from": "Sarah", "to": [a for a in runnable if a in ("H2", "H3")] or ["H2"],
                           "what": f"Nurse {n['full_name']} ({nurse}, {n['hospital_name']}): look across the patients assigned to this nurse."})
        wide = Params(nurse_id=nurse) if nurse and not patient else Params()
        # Handoff: a patient-level request without a patient takes the patient H2 ranks first, if this role may see them.
        if not patient and any(a in PATIENT_ONLY for a in runnable) and "H2" in allowed:
            t0 = time.time()
            yield {"event": "step", "id": "H2", "status": "running"}
            p2 = ag.authorise(cur, "H2", actor, wide)
            out2 = AGENTS["H2"].fn(cur, p2, actor)
            outs["H2"], steps["H2"] = (out2.model_dump(), p2, t0), {"status": "running"}
            yield checked("H2")
            for o in out2.options:
                try:
                    assert_patient(cur, actor, o["id"])
                except HTTPException:
                    continue
                patient = o["id"]
                yield handoff({"from": "H2", "to": [a for a in runnable if a in PATIENT_ONLY],
                               "what": f"Patient {patient}, ranked first by missed sessions{' in this caseload' if nurse else ''} ({o['facts']})."})
                break
            if "H2" not in runnable:
                runnable.insert(0, "H2")
        for a in runnable:
            if a in outs:
                continue
            if a in PATIENT_ONLY and not patient:
                steps[a] = {"status": "needs_information", "message": f"{a} needs a patient. Name one, for example PAT000123."}
                yield {"event": "step", "id": a, **steps[a]}
                continue
            t0 = time.time()
            yield {"event": "step", "id": a, "status": "running"}
            try:
                p = ag.authorise(cur, a, actor, Params(patient_id=patient) if patient else wide if a in ag.NURSE_VIEW else Params())
                outs[a] = (AGENTS[a].fn(cur, p, actor).model_dump(), p, t0)
                steps[a] = {"status": "running"}
                yield checked(a)
            except HTTPException as exc:
                steps[a] = {"status": "refused" if exc.status_code in (403, 404) else "needs_information", "message": _error(exc)}
                yield {"event": "step", "id": a, **steps[a]}
            except Exception as exc:
                log.exception("Sarah agent %s failed", a)
                steps[a] = {"status": "failed", "message": f"{a} could not complete ({type(exc).__name__}). Nothing was changed."}
                yield {"event": "step", "id": a, **steps[a]}
        # Context for the coordinator: H5 receives what H6 proposed and how the risk and eligibility checks ended.
        if "H5" in outs:
            data5 = outs["H5"][0]
            for src in ("H1", "H6"):
                if src in outs and outs[src][0]["summary"]:
                    data5["evidence"].append({"ref": f"E{len(data5['evidence']) + 1}", "label": f"{src} result passed by Sarah", "value": outs[src][0]["summary"][:200], "source": src, "record_id": None})
            if any(s in outs for s in ("H1", "H6")):
                yield handoff({"from": "+".join(s for s in ("H1", "H6") if s in outs), "to": ["H5"], "what": "Their results, so H5 coordinates the next action with them."})
        if patient and ("H6" in outs or "H2" in outs):
            s = _missed_session(cur, patient)
            can = role_of(actor) in load_policy()["workflow_start"]["MISSED_THERAPY"]
            if s:
                approval = {"workflow": "MISSED_THERAPY", "session_id": s["session_id"], "patient_id": patient, "can_start": can,
                            "label": f"Start missed-therapy recovery for session {s['session_id']}",
                            "gates": "The Patient Care Coordinator approves the therapy plan and the Head Nurse approves any nurse change before anything is booked.",
                            "who": None if can else "A Patient Care Coordinator or Head Nurse can start it."}
        if patient and outs and any(a in outs for a in PATIENT_ONLY | {"H2", "H3"}) and all(steps[a]["status"] != "refused" for a in outs):
            status = _status(cur, actor, patient, outs)

    # Gemini reasoning for each agent that has a reasoning task, in parallel and after the database connection is returned.
    reasons = {}
    todo = [a for a in outs if AGENTS[a].reasoning and outs[a][0]["evidence"]]
    if todo:
        with ThreadPoolExecutor(max_workers=6) as pool:
            futures = {pool.submit(ai.reason, a, AGENTS[a].responsibility, outs[a][0], brief=AGENTS[a].brief, tier=AGENTS[a].tier): a for a in todo}
            for f in as_completed(futures):
                a = futures[f]
                reasons[a] = f.result()
                yield {"event": "step", "id": a, "status": "completed" if reasons[a]["status"] == "available" else "degraded", "summary": outs[a][0]["summary"]}

    with get_db_pool().connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        for a, (data, p, t0) in outs.items():
            r = reasons.get(a)
            st = "degraded" if r and r["status"] != "available" else "completed"
            sid = record_agent_step(cur, actor, AGENTS[a], f"Sarah: {AGENTS[a].name}", st, data, r, hospital, p, t0, {"sarah_request": request_id})
            steps[a] = {"status": st, "step_id": sid, "summary": data["summary"], "findings": data["findings"][:8], "evidence": data["evidence"][:12],
                        "missing": data["missing"][:4], "recommendations": data["recommendations"][:4], "reasoning": r, "duration_ms": round((time.time() - t0) * 1000)}
        audit(cur, actor, "agent", "SARAH", "SARAH_REQUEST", {}, {"request_id": request_id, "agents": list(steps), "completed": [a for a in steps if steps[a]["status"] in ("completed", "degraded")],
                                                                  "patient_id": patient, "nurse_id": nurse, "approval_offered": bool(approval)})
    ordered = [{"id": a, "name": AGENTS[a].name, "kind": AGENTS[a].kind, **steps[a]} for a in ORDER if a in steps]
    done = [s for s in ordered if s["status"] in ("completed", "degraded")]
    lines = [f"{s['id']} {s['name']}: {s['summary']}" for s in done] + [f"{s['id']} {s['name']}: {s['message']}" for s in ordered if s not in done]
    lead = next((s for s in ordered if s["id"] == "H5" and s in done), None)
    answer = ((f"Next action: {lead['recommendations'][0]}\n\n" if lead and lead["recommendations"] else "") + "\n".join(lines)) or "No agent ran."
    yield {"event": "result", "data": {"request_id": request_id, "patient_id": patient, "nurse_id": nurse, "steps": ordered, "handoffs": handoffs, "approval": approval,
                                       "status": status, "answer": answer, "duration_ms": round((time.time() - t_all) * 1000), "ai": ai.status()["state"]}}


@router.post("/run")
def run(body: Run, request: Request):
    """Run the care agents and answer once everything has finished."""
    last = None
    for last in _events(_Prep(get_actor(request), body)):
        pass
    return last["data"]


@router.post("/run/stream")
def run_stream(body: Run, request: Request):
    """The same run, reported live as newline-delimited JSON: each agent as it starts, checks records and reasons, then the result."""
    prep = _Prep(get_actor(request), body)  # authorisation and input errors are answered before the stream starts

    def lines():
        try:
            for ev in _events(prep):
                yield json.dumps(jsonable_encoder(ev)) + "\n"
        except HTTPException as exc:
            yield json.dumps({"event": "error", "message": _error(exc)}) + "\n"
        except Exception:
            log.exception("Sarah stream failed")
            yield json.dumps({"event": "error", "message": "Sarah could not finish this request. Nothing was changed."}) + "\n"
    return StreamingResponse(lines(), media_type="application/x-ndjson", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
