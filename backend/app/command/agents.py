"""The Care Compass agent inventory: C1-C6, H1-H6, M1-M6 and S1-S6.

Each agent retrieves scoped records and applies deterministic rules. Agents marked reasoning=True then give Gemini
their own task (`brief`) over those results; where the rules found alternatives, the agent lists them in `options`
and Gemini ranks them (see app.command.ai). Agents never write operational records; approved workflows do.
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.command import weather
from app.command.core import (
    CITY, NON_CLOSED_TICKET, OPEN_SHIPMENT, REGION_HUB, assert_hospital, assert_patient, city_point, device, devices, home_zone, km_between,
    one, replacement_options, road_estimate, role_of, routes, rows, scalar, scope_hospital, sla, technician_options, utcnow, zone_point,
    assert_nurse, caseload_filter, patient_filter,
)
from app.permissions import load_policy


class Params(BaseModel):
    """Allowlisted agent input. Unknown fields are rejected."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    patient_id: str | None = Field(None, pattern=r"^PAT\d{6}$")
    device_id: str | None = Field(None, pattern=r"^DEV\d{6}$")
    hospital_id: str | None = Field(None, pattern=r"^HOSP\d{4}$")
    nurse_id: str | None = Field(None, pattern=r"^NUR\d{4,6}$")
    session_id: str | None = Field(None, pattern=r"^[A-Z0-9-]{3,40}$")
    ticket_id: str | None = Field(None, pattern=r"^[A-Z0-9-]{3,40}$")
    recall_case_id: str | None = Field(None, pattern=r"^[A-Z0-9-]{3,40}$")
    run_id: str | None = Field(None, pattern=r"^RUN-[A-Z0-9-]{3,40}$")
    text: str | None = Field(None, max_length=1000)
    preset: str | None = Field(None, pattern=r"^(clear|rain|storm|ice|heat|fog)$")


class Out(BaseModel):
    """Structured agent output shared by every agent.

    options: alternatives the rules found eligible, [{id, label, facts}], in the rules' order. Gemini may rank them.
    """
    summary: str
    findings: list[str] = []
    evidence: list[dict] = []
    missing: list[str] = []
    recommendations: list[str] = []
    options: list[dict] = []
    data: dict = {}


def option(id_: str, label: str, facts: str) -> dict:
    return {"id": id_, "label": label, "facts": facts}


class E:
    """Collects evidence with stable reference ids."""
    def __init__(self):
        self.items: list[dict] = []

    def add(self, label: str, value: Any, source: str, record: Any = None) -> str:
        ref = f"E{len(self.items) + 1}"
        self.items.append({"ref": ref, "label": label, "value": value if isinstance(value, (int, float, bool)) else str(value),
                           "source": source, "record_id": record})
        return ref


@dataclass(frozen=True)
class Agent:
    id: str
    name: str
    domain: str        # CARE, DEVICE or SHARED
    kind: str          # rule-based, hybrid or service
    responsibility: str
    inputs: tuple[str, ...]
    tables: tuple[str, ...]
    boundary: str
    fn: Callable[[Any, dict, dict], Out]
    reasoning: bool = True
    uses: tuple[str, ...] = field(default=())
    brief: str = ""            # the agent's own reasoning task for Gemini
    tier: str = "standard"     # "light" uses GEMINI_MODEL_LIGHT when set


SYSTEM = {"role": "Administrator", "name": "Care Compass"}


def _hospital(cur, p: dict, actor: dict) -> dict:
    hospital_id = p.get("hospital_id") or scope_hospital(cur, actor) or "HOSP0034"
    row = one(cur, "SELECT * FROM hospitals WHERE hospital_id=%s", (hospital_id,))
    if not row:
        raise HTTPException(404, {"error": "Hospital not found."})
    return row


def site_weather(ev: "E", missing: list, city: str, state: str, hours: int, label: str) -> dict | None:
    """Add the worst forecast hour at a city to the evidence. Weather never blocks an agent: gaps go to `missing`."""
    point = city_point(city, state)
    if not point:
        missing.append(f"{city}, {state} has no map position, so weather was not checked")
        return None
    try:
        fc = weather.forecast(*point)
    except weather.WeatherUnavailable as exc:
        missing.append(f"Weather not checked: {exc}")
        return None
    w = weather.worst(fc, hours)
    ev.add(f"{label}: worst hour in the next {hours} h", f"{w['level']} (risk {w['risk']}): {', '.join(w['reasons'])}", fc["label"], f"{city}, {state}")
    return w


def _patient(cur, p: dict) -> dict:
    row = one(cur, "SELECT p.*, h.hospital_name FROM patients p JOIN hospitals h USING (hospital_id) WHERE patient_id=%s", (p["patient_id"],))
    if not row:
        raise HTTPException(404, {"error": "Patient not found."})
    return row


# ---------------- C: orchestration and governance ----------------
ROUTES = [
    ("DEVICE_RECALL", r"recall|quarantin|manufacturer notice"), ("WEATHER_DISRUPTION", r"storm|weather|snow|ice|flood|hurricane|route|road|heat"),
    ("DEVICE_FAILURE", r"fault|fail|alarm|broken|not working|repair|error code"), ("MISSED_THERAPY", r"missed|no.show|therapy|visit|adheren"),
    ("EQUIPMENT_REQUEST", r"need (a|an)|request|allocate|pump for|monitor for|equipment"),
]
ROUTE_AGENTS = {"DEVICE_FAILURE": "M1 M2 M4 H1 S3 M5 H5 M6", "DEVICE_RECALL": "M3 M1 S1 H1 S3 M5 H5 M6",
                "WEATHER_DISRUPTION": "S4 S3 S2 H2 H5", "MISSED_THERAPY": "H2 H1 H4 H6 S3 H5", "EQUIPMENT_REQUEST": "C2 H4 M2 S3 H5"}


ROUTE_PURPOSE = {"DEVICE_FAILURE": "a device is faulty, alarming or broken", "DEVICE_RECALL": "a manufacturer recall or quarantine notice",
                 "WEATHER_DISRUPTION": "weather or road conditions threaten visits or deliveries", "MISSED_THERAPY": "a therapy session or visit was missed",
                 "EQUIPMENT_REQUEST": "a patient or unit needs a device allocated"}


def c1(cur, p, actor) -> Out:
    raw = (p.get("text") or "").strip()
    text = raw.lower()
    scores = [(len(re.findall(rx, text)), wf) for wf, rx in ROUTES]
    best = max(scores, key=lambda s: s[0])
    allowed = load_policy()["workflow_start"]
    ev = E()
    ev.add("Request text", raw[:300], "request")
    for n, wf in sorted(scores, reverse=True):
        if n:
            ev.add(f"Rule matches for {wf.replace('_', ' ').lower()}", n, "routing rules")
    # Gemini may rank the workflows when wording is unusual; the person still chooses and starts it.
    opts = [option(wf, wf.replace("_", " ").lower(), f"for when {ROUTE_PURPOSE[wf]}; rule matches {n}; agents {ROUTE_AGENTS[wf]}")
            for n, wf in sorted(scores, key=lambda x: -x[0])]
    if not best[0]:
        return Out(summary="No routing rule matches this request.", evidence=ev.items, missing=["What happened, and which patient, device or site is affected"],
                   recommendations=["Describe the event, or ask S6 an information question."], options=opts, data={"workflow": None})
    wf = best[1]
    ev.add("Rule choice", wf, "routing rules")
    can = role_of(actor) in allowed[wf]
    return Out(summary=f"Route to {wf.replace('_', ' ').lower()}.", findings=[f"{best[0]} matching term(s)", f"Agents: {ROUTE_AGENTS[wf]}"],
               evidence=ev.items, recommendations=["Start the workflow." if can else f"Hand over to: {', '.join(allowed[wf])}."], options=opts,
               data={"workflow": wf, "agents": ROUTE_AGENTS[wf].split(), "can_start": can})


def c2(cur, p, actor) -> Out:
    hospital = scope_hospital(cur, actor)
    q = ("SELECT status,count(*) n,min(updated_at) oldest FROM cc_workflow_runs WHERE (%s::text IS NULL OR hospital_id=%s) GROUP BY 1", (hospital, hospital))
    counts = {r["status"]: r for r in rows(cur, *q)}
    ev = E()
    for k, r in counts.items():
        ev.add(f"Runs {k.replace('_', ' ')}", r["n"], "cc_workflow_runs")
    stuck = rows(cur, """SELECT run_id,title,updated_at FROM cc_workflow_runs WHERE status='awaiting_approval' AND updated_at<NOW()-INTERVAL '4 hours'
                         AND (%s::text IS NULL OR hospital_id=%s) ORDER BY updated_at LIMIT 10""", (hospital, hospital))
    for r in stuck:
        ev.add("Waiting over 4 hours", r["title"], "cc_workflow_runs", r["run_id"])
    live = sum(counts[k]["n"] for k in ("running", "awaiting_approval") if k in counts)
    return Out(summary=f"{live} live workflow(s), {len(stuck)} waiting more than 4 hours for a decision.", evidence=ev.items,
               findings=[f"{k.replace('_', ' ')}: {r['n']}" for k, r in counts.items()] or ["No workflow has been started yet"],
               recommendations=[f"Decide {r['run_id']}: {r['title']}" for r in stuck[:3]])


def c3(cur, p, actor) -> Out:
    pol, ev = load_policy(), E()
    gates = pol["approval_gates"]
    for g, r in gates.items():
        ev.add(f"Gate {g}", ", ".join(r), "access policy")
    ev.add("Nurse assignment fields", "H6 only", "access policy")
    bad = scalar(cur, "SELECT count(*) FROM cc_approvals WHERE status<>'pending' AND NOT (decided_role = ANY(%s))", (sorted({x for r in gates.values() for x in r}),))
    ev.add("Decisions by an unlisted role", bad, "cc_approvals")
    return Out(summary=f"{len(gates)} approval gates enforced by the server. {bad} decision(s) by an unlisted role.", evidence=ev.items,
               findings=["Agents have no write access; approved workflows write in one transaction", "Unlisted roles are denied by default",
                         "Patient names are limited to direct-care personas"],
               recommendations=[] if not bad else ["Review the decisions recorded by unlisted roles."])


def c4(cur, p, actor) -> Out:
    subject = p.get("run_id") or p.get("device_id") or p.get("patient_id")
    if not subject:
        raise HTTPException(422, {"error": "Choose a workflow, device or patient."})
    ev = E()
    runs = rows(cur, "SELECT run_id,title,status,created_at FROM cc_workflow_runs WHERE run_id=%s OR subject_id=%s OR patient_id=%s OR input->>'device_id'=%s ORDER BY created_at DESC LIMIT 10", (subject,) * 4)
    history = rows(cur, "SELECT action,performed_by,event_datetime_utc FROM audit_log WHERE entity_id=%s ORDER BY event_datetime_utc DESC LIMIT 15", (subject,))
    for r in runs:
        ev.add(r["title"], r["status"], "cc_workflow_runs", r["run_id"])
    for h in history:
        ev.add(h["action"], f"{h['performed_by']} at {h['event_datetime_utc']:%Y-%m-%d %H:%M}", "audit_log", subject)
    return Out(summary=f"{len(runs)} workflow(s) and {len(history)} audit record(s) for {subject}.", evidence=ev.items,
               findings=[f"{r['title']}: {r['status'].replace('_', ' ')}" for r in runs], missing=[] if runs or history else ["No earlier activity is recorded"])


def c5(cur, p, actor) -> Out:
    pol = load_policy()["approval_gates"]
    mine = [g for g, r in pol.items() if role_of(actor) in r]
    hospital, ev = scope_hospital(cur, actor), E()
    pending = rows(cur, "SELECT * FROM cc_approvals WHERE status='pending' AND gate=ANY(%s) AND (%s::text IS NULL OR hospital_id IS NULL OR hospital_id=%s) ORDER BY requested_at LIMIT 30", (mine, hospital, hospital))
    for a in pending:
        ev.add(a["title"], f"waiting since {a['requested_at']:%Y-%m-%d %H:%M}", "cc_approvals", a["approval_id"])
    return Out(summary=f"{len(pending)} decision(s) waiting for your role.", evidence=ev.items, findings=[a["title"] for a in pending],
               recommendations=["Open the oldest decision first."] if pending else [], data={"gates": mine})


def c6(cur, p, actor) -> Out:
    ev = E()
    r = one(cur, "SELECT count(*) total,count(*) FILTER (WHERE event_datetime_utc>NOW()-INTERVAL '24 hours') today,count(*) FILTER (WHERE COALESCE(TRIM(performed_by),'')='') anon FROM audit_log")
    ev.add("Audit records", r["total"], "audit_log"); ev.add("Last 24 hours", r["today"], "audit_log"); ev.add("Without an actor", r["anon"], "audit_log")
    gap = scalar(cur, "SELECT count(*) FROM cc_workflow_runs w WHERE status='completed' AND NOT EXISTS (SELECT 1 FROM audit_log a WHERE a.entity_id=w.run_id)")
    ev.add("Completed workflows without an audit record", gap, "cc_workflow_runs")
    return Out(summary=f"{r['total']} audit records; {r['anon']} without an actor; {gap} completed workflow(s) without a record.", evidence=ev.items,
               findings=[f"{r['today']} recorded in the last 24 hours"], recommendations=[] if not (gap or r["anon"]) else ["Investigate the incomplete records."])


# ---------------- H: care ----------------
def h1(cur, p, actor) -> Out:
    from app.h1.classification import assess_context
    from app.h1.context import retrieve_patient_context
    result = assess_context(retrieve_patient_context(cur, SYSTEM, p["patient_id"], uuid.uuid4()), assessed_at=utcnow())
    ev, order = E(), {"critical": 0, "high": 1, "moderate": 2, "low": 3, "unspecified": 4}
    factors = sorted(result.factors, key=lambda f: order.get(f.priority, 5))
    for f in factors[:12]:
        ev.add(f.factor_code.replace("_", " "), f.priority, f.category, f.evidence[0].record_id if f.evidence and hasattr(f.evidence[0], "record_id") else None)
    top = factors[0].priority if factors else "unspecified"
    return Out(summary=f"Highest recorded priority: {top}. {len(factors)} active signal(s).", evidence=ev.items,
               findings=[f"{f.factor_code.replace('_', ' ')} ({f.priority})" for f in factors[:8]], missing=result.data_quality_warnings[:4],
               recommendations=["Clinical review of the highest-priority signals." if top in ("critical", "high") else "Continue routine monitoring."],
               data={"priority": top, "signals": len(factors)})


def h2(cur, p, actor) -> Out:
    ev = E()
    if p.get("patient_id"):
        r = one(cur, """SELECT count(*) FILTER (WHERE session_status='Completed') done,count(*) FILTER (WHERE session_status='Missed') missed,
              count(*) FILTER (WHERE session_status='Scheduled' AND scheduled_datetime_utc<NOW()) overdue,
              count(*) FILTER (WHERE session_status='Scheduled' AND scheduled_datetime_utc>=NOW()) upcoming FROM therapy_sessions WHERE patient_id=%s""", (p["patient_id"],))
        for k, v in r.items():
            ev.add(f"Sessions {k}", v, "therapy_sessions", p["patient_id"])
        due = r["done"] + r["missed"] + r["overdue"]
        rate = round(100 * r["done"] / due) if due else None
        return Out(summary=f"Adherence {rate}% ({r['done']} of {due} due sessions completed)." if due else "No session has fallen due yet.", evidence=ev.items,
                   findings=[f"{r['missed']} missed", f"{r['overdue']} past due and still marked scheduled"], missing=[] if due else ["No due sessions to measure"],
                   recommendations=["Start missed-therapy recovery."] if r["missed"] else [], data={**r, "adherence": rate})
    where, params, label = _care_scope(cur, p, actor)
    worst = rows(cur, f"""SELECT s.patient_id,count(*) FILTER (WHERE session_status='Missed') missed,count(*) FILTER (WHERE session_status='Completed') done
          FROM therapy_sessions s JOIN patients p USING (patient_id) WHERE {where} AND p.discharge_status<>'Discharged' AND s.scheduled_datetime_utc<NOW()
          GROUP BY 1 HAVING count(*) FILTER (WHERE session_status='Missed')>0 ORDER BY 2 DESC,3,1 LIMIT 8""", params)
    findings = [f"{w['patient_id']}: {w['missed']} missed, {w['done']} completed" for w in worst]
    if p.get("nurse_id"):
        n = assert_nurse(cur, actor, p["nurse_id"])
        r = one(cur, f"""SELECT count(DISTINCT p.patient_id) patients,count(s.session_id) FILTER (WHERE s.session_status='Completed') done,
              count(s.session_id) FILTER (WHERE s.session_status='Missed') missed,
              count(s.session_id) FILTER (WHERE s.session_status='Missed' AND s.scheduled_datetime_utc>NOW()-INTERVAL '30 days') missed_30d,
              count(s.session_id) FILTER (WHERE s.session_status='Scheduled' AND s.scheduled_datetime_utc>=NOW()) upcoming
              FROM patients p LEFT JOIN therapy_sessions s ON s.patient_id=p.patient_id
              WHERE {where} AND p.discharge_status<>'Discharged'""", params)
        ev.add("Nurse", f"{n['full_name']} · {n['specialty']} · {n['shift']} · {n['employment_status']}", "nurses", n["nurse_id"])
        ev.add("Hospital", n["hospital_name"], "nurses", n["nurse_id"])
        ev.add("Recorded load", f"{n['current_patient_load']} of {n['patient_assignment_capacity']}", "nurses", n["nurse_id"])
        ev.add("Patients in care assigned", r["patients"], "nurse_patient_assignment", n["nurse_id"])
        for k, lab in (("done", "Sessions completed to date"), ("missed", "Sessions missed to date"), ("missed_30d", "Missed in the last 30 days"), ("upcoming", "Sessions booked ahead")):
            ev.add(lab, r[k], "therapy_sessions")
        summary = (f"{n['full_name']} ({n['nurse_id']}, {n['hospital_name']}): {r['patients']} patient(s) in care; "
                   f"{r['done']} completed and {r['missed']} missed session(s) to date ({r['missed_30d']} missed in the last 30 days); {len(worst)} patient(s) with missed sessions.")
        findings = [f"{r['upcoming']} session(s) booked ahead"] + findings
    else:
        summary = f"{len(worst)} patient(s) with the most missed sessions {label}."
        if role_of(actor) != "Nurse":
            # Oversight view: whose caseloads carry the missed sessions.
            hs, hp = ("p.hospital_id=%s", [p["hospital_id"]]) if p.get("hospital_id") else patient_filter(cur, actor)
            by_nurse = rows(cur, f"""SELECT n.nurse_id,n.full_name,h.hospital_name,count(*) missed FROM therapy_sessions s JOIN patients p USING (patient_id)
                  JOIN nurses n ON n.nurse_id=p.assigned_nurse_id JOIN hospitals h ON h.hospital_id=n.hospital_id
                  WHERE {hs} AND s.session_status='Missed' AND s.scheduled_datetime_utc>NOW()-INTERVAL '30 days' AND p.discharge_status<>'Discharged'
                  GROUP BY 1,2,3 ORDER BY 4 DESC,1 LIMIT 5""", hp)
            for b in by_nurse:
                ev.add(f"{b['nurse_id']} caseload missed, last 30 days", b["missed"], "therapy_sessions", b["nurse_id"])
            findings = [f"Nurse {b['full_name']} ({b['nurse_id']}, {b['hospital_name']}): {b['missed']} missed in 30 days" for b in by_nurse] + findings
    for w in worst:
        ev.add(f"{w['patient_id']} missed", w["missed"], "therapy_sessions", w["patient_id"])
    return Out(summary=summary, evidence=ev.items, findings=findings, recommendations=["Recover the most recent missed session first."] if worst else [],
               options=[option(w["patient_id"], w["patient_id"], f"{w['missed']} missed, {w['done']} completed") for w in worst])


def _care_scope(cur, p: dict, actor: dict) -> tuple[str, list, str]:
    """Patients a care agent looks across when no patient is named: one nurse's caseload, one hospital, or the actor's scope."""
    if p.get("nurse_id"):
        n = assert_nurse(cur, actor, p["nurse_id"])
        where, params = caseload_filter(n["nurse_id"])
        return where, params, f"in {n['full_name']}'s caseload"
    if p.get("hospital_id"):
        return "p.hospital_id=%s", [p["hospital_id"]], f"at {_hospital(cur, p, actor)['hospital_name']}"
    where, params = patient_filter(cur, actor)
    if role_of(actor) == "Nurse":
        return where, params, "in your caseload"
    h = scope_hospital(cur, actor)
    return where, params, f"at {_hospital(cur, p, actor)['hospital_name']}" if h else "across all hospitals"


def h3(cur, p, actor) -> Out:
    label = ""
    if p.get("patient_id"):
        where, params = "pa.patient_id=%s", [p["patient_id"]]
    else:
        pw, params, label = _care_scope(cur, p, actor)
        where = f"pa.patient_id IN (SELECT p.patient_id FROM patients p WHERE {pw})"
    ds, ev = devices(cur, where, params), E()
    issues = [d for d in ds if not d["ready"] or d["open_alarms"]]
    for d in issues[:12]:
        ev.add(f"{d['device_type']} {d['device_id']}", "; ".join(b for b in d["blocks"] if b != "in use by a patient") or f"{d['open_alarms']} open alarm(s)", "medical_devices", d["device_id"])
    if not ev.items:
        ev.add("Patient-assigned devices checked", len(ds), "device_patient_assignment")
    return Out(summary=f"{len(issues)} of {len(ds)} patient-assigned device(s) need attention{' ' + label if label else ''}.", evidence=ev.items,
               findings=[f"{d['device_id']} with {d['assigned_patient_id']}: {', '.join(b for b in d['blocks'] if b != 'in use by a patient') or 'open alarm'}" for d in issues[:8]],
               recommendations=[f"Report {issues[0]['device_id']} and check for a replacement."] if issues else [], data={"devices": [d["device_id"] for d in issues]})


def h4(cur, p, actor) -> Out:
    pt, ev = _patient(cur, p), E()
    ep = one(cur, "SELECT * FROM therapy_episodes WHERE patient_id=%s ORDER BY (status='Active') DESC,start_datetime_utc DESC LIMIT 1", (pt["patient_id"],))
    active = pt["discharge_status"].lower() not in ("discharged", "closed", "inactive")
    ev.add("Care status", pt["discharge_status"], "patients", pt["patient_id"])
    ev.add("Assigned nurse on record", bool(pt["assigned_nurse_id"]), "patients", pt["patient_id"])
    if ep:
        ev.add("Therapy episode", f"{ep['status']}, {ep['care_plan_tier']}", "therapy_episodes", ep["therapy_episode_id"])
        ev.add("Planned end", f"{ep['planned_end_datetime_utc']:%Y-%m-%d}", "therapy_episodes", ep["therapy_episode_id"])
    checks = {"Patient is in active care": active, "Active therapy episode": bool(ep and ep["status"] == "Active"), "Named nurse": bool(pt["assigned_nurse_id"])}
    ok = all(checks.values())
    return Out(summary="Eligible for care-plan actions." if ok else "Not eligible: " + "; ".join(k for k, v in checks.items() if not v) + ".", evidence=ev.items,
               findings=[f"{'Pass' if v else 'Fail'}: {k}" for k, v in checks.items()],
               missing=["Payer and coverage rules are not in this dataset", "Clinician orders are not in this dataset"], data={"eligible": ok, "in_care": active, "episode_id": ep and ep["therapy_episode_id"]})


def h5(cur, p, actor) -> Out:
    pt, ev = _patient(cur, p), E()
    adherence, elig, dev = h2(cur, p, actor), h4(cur, p, actor), h3(cur, p, actor)
    risk = h1(cur, p, actor) if elig.data["in_care"] else None
    ev.add("H4 eligibility", elig.summary, "H4"); ev.add("H2 adherence", adherence.summary, "H2"); ev.add("H3 devices", dev.summary, "H3")
    if risk:
        ev.add("H1 priority", risk.data["priority"], "H1")
    cases = scalar(cur, "SELECT count(*) FROM intervention_cases WHERE patient_id=%s AND status IN ('Open','Assigned')", (pt["patient_id"],))
    ev.add("Open interventions", cases, "intervention_cases")
    act = []
    if not elig.data["in_care"]:
        act.append("No care action: the patient is not in active care.")
    else:
        if dev.data["devices"]:
            act.append(f"Resolve the device issue on {dev.data['devices'][0]}.")
        if risk and risk.data["priority"] in ("critical", "high"):
            act.append("Request clinical review of the recorded high-priority signals.")
        if adherence.data.get("missed"):
            act.append("Recover the most recent missed session.")
        if not act:
            act.append("Continue the current plan.")
    return Out(summary=act[0], evidence=ev.items, findings=[x.summary for x in (risk, adherence, elig, dev) if x], recommendations=act, missing=elig.missing,
               options=[option(f"A{i + 1}", a, "proposed by the care rules") for i, a in enumerate(act)] if len(act) > 1 else [], data={"actions": act})


def h6(cur, p, actor) -> Out:
    from app.routes.h6_agent import _recommendations
    pt, ev = _patient(cur, p), E()
    specialty = p.get("specialty") or scalar(cur, "SELECT specialty FROM nurses WHERE nurse_id=%s", (pt["assigned_nurse_id"],))
    rec = _recommendations(cur, pt["patient_id"], specialty)
    for c in rec["ranked_candidates"][:5]:
        ev.add(f"Eligible {c['nurse_id']}", "; ".join(c["reasons"]), "nurses", c["nurse_id"])
    for c in rec["excluded_candidates"][:5]:
        ev.add(f"Excluded {c['nurse_id']}", c["reason"], "nurses", c["nurse_id"])
    top, missing = rec["ranked_candidates"][:1], rec["limitations"][:2]
    wx = site_weather(ev, missing, pt["city"], pt["state"], 24, "Home-visit travel weather")
    return Out(summary=f"{len(rec['ranked_candidates'])} eligible nurse(s) for {specialty}; {len(rec['excluded_candidates'])} excluded." + (f" Travel weather: {wx['level']}." if wx and wx["level"] != "go" else ""), evidence=ev.items,
               findings=[f"{c['nurse_id']}: {'; '.join(c['reasons'])}" for c in rec["ranked_candidates"][:4]], missing=missing,
               options=[option(c["nurse_id"], c["nurse_id"], "; ".join(c["reasons"])) for c in rec["ranked_candidates"][:6]],
               recommendations=[f"{'Keep' if top[0]['is_current_assignment'] else 'Propose'} {top[0]['nurse_id']}; the Head Nurse approves any change."] if top else ["Escalate: no eligible nurse."],
               data={"specialty": specialty, "candidates": rec["ranked_candidates"], "excluded": rec["excluded_candidates"]})


# ---------------- M: devices ----------------
def m1(cur, p, actor) -> Out:
    d, ev = device(cur, p["device_id"]), E()
    for label, v in (("Type", d["device_type"]), ("Model", f"{d['manufacturer']} {d['model']}"), ("Serial", d["serial_number"]), ("Location", f"{d['zone_label']}, floor {d['floor']}"),
                     ("Status", d["operational_status"]), ("Assigned to a patient", bool(d["assigned_patient_id"]))):
        ev.add(label, v, "medical_devices", d["device_id"])
    return Out(summary=f"{d['device_type']} {d['device_id']} at {d['hospital_name']}, {d['zone_label']}.", evidence=ev.items, findings=d["blocks"] or ["No allocation block"],
               missing=["Lot number is not recorded in the approved schema, so recall matching uses the device id and model"],
               data={"device": {k: d[k] for k in ("device_id", "device_type", "hospital_id", "zone", "use_state", "assigned_patient_id")}})


def m2(cur, p, actor) -> Out:
    ev = E()
    if p.get("device_id"):
        d = device(cur, p["device_id"])
        asof = scalar(cur, "SELECT max(telemetry_timestamp_utc) FROM medical_devices")
        lag = round((asof - d["telemetry_timestamp_utc"]).total_seconds() / 3600)
        for label, v in (("Health score", float(d["health_score"])), ("Battery %", d["battery_percent"]), ("Temperature C", float(d["temperature_c"])), ("Open alarms", d["open_alarms"]), ("Telemetry lag, hours", lag)):
            ev.add(label, v, "medical_devices", d["device_id"])
        for a in rows(cur, "SELECT alarm_id,alarm_type,severity,status FROM device_alarms WHERE device_id=%s ORDER BY triggered_datetime_utc DESC LIMIT 5", (d["device_id"],)):
            ev.add(f"Alarm {a['alarm_type']}", f"{a['severity']}, {a['status']}", "device_alarms", a["alarm_id"])
        flags = [b for b in d["blocks"] if b != "in use by a patient"]
        return Out(summary=f"{d['device_id']} is {'healthy' if not flags else 'not ready: ' + flags[0]}.", evidence=ev.items, findings=flags or ["All readiness checks pass"],
                   missing=["No live telemetry feed is connected; values are the last recorded reading"], recommendations=["Remove from use and raise a service ticket."] if flags else [])
    h = _hospital(cur, p, actor)
    ds = devices(cur, "d.hospital_id=%s", (h["hospital_id"],))
    bad = [d for d in ds if not d["ready"]]
    ev.add("Devices checked", len(ds), "medical_devices", h["hospital_id"])
    for d in bad[:12]:
        ev.add(d["device_id"], "; ".join(d["blocks"]), "medical_devices", d["device_id"])
    return Out(summary=f"{len(bad)} of {len(ds)} devices at {h['hospital_name']} are not ready.", evidence=ev.items, findings=[f"{d['device_type']} {d['device_id']}: {d['blocks'][-1]}" for d in bad[:8]],
               recommendations=["Service the devices that are with patients first."] if bad else [])


def m3(cur, p, actor) -> Out:
    ev, hospital = E(), p.get("hospital_id") or scope_hospital(cur, actor)
    rs = rows(cur, """SELECT r.*,d.manufacturer dm,d.model dmodel,d.device_type,d.hospital_id,h.hospital_name,a.patient_id FROM recall_cases r JOIN medical_devices d USING (device_id)
         JOIN hospitals h ON h.hospital_id=d.hospital_id LEFT JOIN device_patient_assignment a ON a.device_id=d.device_id AND a.active_status
         WHERE LOWER(r.status)<>'closed' AND (%s::text IS NULL OR r.device_id=%s) AND (%s::text IS NULL OR d.hospital_id=%s)
         ORDER BY (a.patient_id IS NOT NULL) DESC,CASE r.severity WHEN 'Critical' THEN 0 WHEN 'High' THEN 1 ELSE 2 END,r.recall_case_id LIMIT 20""", (p.get("device_id"),) * 2 + (hospital,) * 2)
    for r in rs[:12]:
        ev.add(f"{r['recall_case_id']} {r['device_type']} {r['device_id']}", f"{r['severity']}, {r['status']}, {'with a patient' if r['patient_id'] else 'not with a patient'}", "recall_cases", r["recall_case_id"])
    fw = one(cur, "SELECT * FROM firmware_campaigns ORDER BY selection_datetime_utc DESC LIMIT 1")
    if fw:
        ev.add(f"Firmware {fw['target_firmware_version']}", f"{fw['success_count']} of {fw['selected_device_count']} updated, {fw['failed_rollback_count']} rolled back", "firmware_campaigns", fw["campaign_id"])
    mismatch = [r for r in rs if (r["manufacturer"], r["model"]) != (r["dm"], r["dmodel"])]
    urgent = [r for r in rs if r["patient_id"]]
    return Out(summary=f"{len(rs)} open recall(s); {len(urgent)} device(s) still with a patient.", evidence=ev.items, findings=[f"{r['recall_case_id']}: {r['recommended_action']}" for r in rs[:6]],
               missing=[f"{r['recall_case_id']}: recall label does not match the device record" for r in mismatch[:3]],
               recommendations=[f"Start recall response for {urgent[0]['recall_case_id']}."] if urgent else [],
               options=[option(r["recall_case_id"], f"{r['device_type']} {r['device_id']}", f"{r['severity']}, {r['status']}, {'with a patient' if r['patient_id'] else 'not with a patient'}") for r in rs[:8]],
               data={"recalls": [r["recall_case_id"] for r in rs]})


M4_WEIGHTS = "health 45, overdue maintenance 20, open alarms 20, battery 10, not operational 15"


def failure_risk(d: dict) -> tuple[int, list[str]]:
    """Transparent placeholder weights, capped at 100. Not a trained model."""
    overdue = d["next_maintenance_due"] < utcnow().date()
    parts = [(round((100 - float(d["health_score"])) * .45), "health score"), (20 if overdue else 0, "maintenance overdue"), (min(20, 10 * d["open_alarms"]), "open alarms"),
             (10 if d["battery_percent"] < 20 else 0, "low battery"), (15 if d["operational_status"].lower() != "operational" else 0, f"status {d['operational_status']}")]
    return min(100, sum(x for x, _ in parts)), [f"{t} +{x}" for x, t in parts if x]


def m4(cur, p, actor) -> Out:
    ev = E()
    ds = [device(cur, p["device_id"])] if p.get("device_id") else devices(cur, "d.hospital_id=%s", (_hospital(cur, p, actor)["hospital_id"],))
    ranked = sorted(((*failure_risk(d), d) for d in ds), key=lambda x: (-x[0], x[2]["device_id"]))[:8]
    for score, why, d in ranked:
        ev.add(f"{d['device_type']} {d['device_id']}", f"{score}/100: {', '.join(why) or 'no contributing factor'}", "medical_devices", d["device_id"])
    s, _, d = ranked[0]
    return Out(summary=f"Highest failure risk: {d['device_id']} at {s}/100.", evidence=ev.items, findings=[f"{d['device_id']}: {s}/100" for s, _, d in ranked],
               missing=[f"Weights are placeholders ({M4_WEIGHTS}), not a validated model"], recommendations=["Inspect devices scoring 50 or more."] if s >= 50 else [],
               options=[option(d["device_id"], f"{d['device_type']} {d['device_id']}", f"{s}/100: {', '.join(w) or 'no factor'}; {'with a patient' if d['assigned_patient_id'] else 'not with a patient'}") for s, w, d in ranked] if len(ranked) > 1 else [],
               data={"ranked": [{"device_id": d["device_id"], "device_type": d["device_type"], "score": s, "why": w} for s, w, d in ranked]})


def m5(cur, p, actor) -> Out:
    d, ev = device(cur, p["device_id"]), E()
    techs, reps = technician_options(cur, d), replacement_options(cur, d)
    for t in techs:
        ev.add(t["technician_id"], f"{t['specialization']}, {t['availability']}, workload {t['workload']}, about {t['km']} km ({t.get('basis', 'estimate')})", "technician_master", t["technician_id"])
    for r in reps["eligible"][:4]:
        ev.add(f"Replacement {r['device_id']}", f"{r['hospital']}, {r['zone']}, health {r['health_score']}", "medical_devices", r["device_id"])
    if not ev.items:
        ev.add("Options found", 0, "technician_master")
    missing = ["Vendor contract terms and prices are not in this dataset"]
    wx = site_weather(ev, missing, d["city"], d["state"], 12, "Weather at the hospital")
    rec = ([f"Replace with {reps['eligible'][0]['device_id']}"] if reps["eligible"] else ["Source a loan device: none is eligible"]) + ([f"Send {techs[0]['technician_id']}"] if techs else ["Escalate: no technician is free"])
    if wx and wx["level"] != "go" and techs and techs[0]["km"]:
        rec.append(f"Expect technician travel delays: weather is {wx['level']} at the hospital.")
    opts = [option(r["device_id"], f"Replacement {r['device_id']}", f"{r['hospital']}, {r['zone']}, health {r['health_score']}" + (f", {r['km']} km ({r['basis']})" if r.get("remote") else f", {r['metres']} m on campus")) for r in reps["eligible"][:4]] + \
           [option(t["technician_id"], f"Technician {t['technician_id']}", f"{t['specialization']}, {t['availability']}, workload {t['workload']}" + (f", {t['km']} km, about {t['eta_min']} min ({t['basis']})" if t["km"] is not None else "")) for t in techs[:4]]
    return Out(summary="; ".join(rec[:2]) + ".", evidence=ev.items, findings=[f"{len(reps['eligible'])} eligible replacement(s), {len(reps['excluded'])} excluded", f"{len(techs)} technician(s) free"],
               missing=missing, recommendations=rec, options=opts, data={"technicians": techs, "replacements": reps})


EVIDENCE_ITEMS = {"fault_confirmed": "Fault confirmed", "work_performed": "Work performed", "safety_test": "Safety test passed", "device_cleaned": "Device cleaned"}


def m6(cur, p, actor) -> Out:
    ev, hospital = E(), scope_hospital(cur, actor)
    ts = rows(cur, f"""SELECT t.*,(SELECT count(*) FROM cc_ticket_evidence e WHERE e.ticket_id=t.ticket_id) ev FROM service_tickets t WHERE {NON_CLOSED_TICKET}
          AND (%s::text IS NULL OR t.ticket_id=%s) AND (%s::text IS NULL OR t.hospital_id=%s)""", (p.get("ticket_id"),) * 2 + (hospital,) * 2)
    for t in ts:
        t.update(sla(t))
    by = {k: [t for t in ts if t["sla_state"] == k] for k in ("breached", "at_risk", "on_track", "backlog")}
    for k, v in by.items():
        ev.add(f"Tickets {k.replace('_', ' ')}", len(v), "service_tickets")
    for t in (by["breached"] + by["at_risk"])[:6]:
        ev.add(t["ticket_id"], f"{t['status']}, {t['minutes_left']} min left, evidence {t['ev']}/4", "service_tickets", t["ticket_id"])
    return Out(summary=f"{len(by['breached'])} breached, {len(by['at_risk'])} at risk, {len(by['on_track'])} on track, {len(by['backlog'])} in historical backlog.", evidence=ev.items,
               findings=[f"{t['ticket_id']}: evidence {t['ev']} of 4" for t in (by["breached"] + by["at_risk"])[:5]], recommendations=["Complete the at-risk tickets first."] if by["at_risk"] or by["breached"] else [],
               options=[option(t["ticket_id"], t["ticket_id"], f"{t['sla_state'].replace('_', ' ')}, {t['status']}, {t['minutes_left']} min left, evidence {t['ev']}/4") for t in (by["breached"] + by["at_risk"])[:6]] if len(by["breached"] + by["at_risk"]) > 1 else [])


# ---------------- S: shared intelligence ----------------
def s1(cur, p, actor) -> Out:
    ev = E()
    checks = {
        "Recall label differs from device record": "SELECT count(*) FROM recall_cases r JOIN medical_devices d USING (device_id) WHERE (r.manufacturer,r.model)<>(d.manufacturer,d.model)",
        "Inventory arithmetic errors": "SELECT count(*) FROM inventory WHERE available_qty<>on_hand_qty-reserved_qty",
        "Patients without exactly one active nurse": "SELECT count(*) FROM patients p WHERE (SELECT count(*) FROM nurse_patient_assignment a WHERE a.patient_id=p.patient_id AND a.active_status)<>1",
        "Nurse load differs from assignments": "SELECT count(*) FROM nurses n WHERE current_patient_load<>(SELECT count(*) FROM nurse_patient_assignment a WHERE a.nurse_id=n.nurse_id AND a.active_status)",
        "Devices assigned to discharged patients": "SELECT count(*) FROM device_patient_assignment a JOIN patients p USING (patient_id) WHERE a.active_status AND p.discharge_status='Discharged'",
        "Sessions past due but still scheduled": "SELECT count(*) FROM therapy_sessions WHERE session_status='Scheduled' AND scheduled_datetime_utc<NOW()-INTERVAL '1 day'",
        "Shipments past ETA and still open": f"SELECT count(*) FROM logistics_shipments s WHERE {OPEN_SHIPMENT} AND estimated_delivery_utc<NOW()"}
    result = {k: scalar(cur, q) for k, q in checks.items()}
    result["Hospitals whose coordinates do not match their city"] = sum(1 for h in rows(cur, "SELECT city,state,latitude,longitude FROM hospitals")
        if (c := city_point(h["city"], h["state"])) and km_between(c, (float(h["latitude"]), float(h["longitude"]))) > 100)
    for k, v in result.items():
        ev.add(k, v, "data quality rules")
    bad = {k: v for k, v in result.items() if v}
    return Out(summary=f"{len(bad)} of {len(result)} data checks found a problem.", evidence=ev.items, findings=[f"{k}: {v}" for k, v in bad.items()],
               options=[option(f"Q{i + 1}", k, f"{v} record(s)") for i, (k, v) in enumerate(bad.items())] if len(bad) > 1 else [],
               recommendations=["Use city-centre positions on maps until coordinates are corrected."] if "Hospitals whose coordinates do not match their city" in bad else [], data=result)


def s2(cur, p, actor) -> Out:
    ev = E()
    low = rows(cur, "SELECT i.*,d.name FROM inventory i JOIN distribution_centers d USING (distribution_center_id) WHERE available_qty<=reorder_threshold ORDER BY available_qty::float/reorder_threshold")
    late = one(cur, f"SELECT count(*) n,count(*) FILTER (WHERE priority='Critical') crit FROM logistics_shipments s WHERE {OPEN_SHIPMENT} AND shipment_status IN ('Delayed','Exception') AND estimated_delivery_utc>NOW()-INTERVAL '2 days'")
    risk = scalar(cur, "SELECT count(*) FROM patient_supply_plan WHERE stockout_risk IN ('High','Critical')")
    for i in low[:8]:
        ev.add(f"{i['item_name']} at {i['name']}", f"{i['available_qty']} available, reorder at {i['reorder_threshold']}", "inventory", i["inventory_id"])
    ev.add("Delayed shipments in the live window", late["n"], "logistics_shipments"); ev.add("Of those, critical", late["crit"], "logistics_shipments")
    ev.add("Patients with high stock-out risk", risk, "patient_supply_plan")
    missing, rec = [], [f"Raise a requisition for {low[0]['item_name']}."] if low else []
    # Weather at the destinations of the most urgent delayed deliveries (at most three cities; answers are cached).
    for d in rows(cur, f"""SELECT h.city,h.state,count(*) n FROM logistics_shipments s JOIN hospitals h ON h.hospital_id=s.destination_hospital_id
            WHERE {OPEN_SHIPMENT} AND shipment_status IN ('Delayed','Exception') AND estimated_delivery_utc BETWEEN NOW()-INTERVAL '2 days' AND NOW()+INTERVAL '3 days'
            GROUP BY 1,2 ORDER BY count(*) FILTER (WHERE priority='Critical') DESC, 3 DESC, 1 LIMIT 3"""):
        w = site_weather(ev, missing, d["city"], d["state"], 48, f"Delivery weather, {d['city']} ({d['n']} delayed)")
        if w and w["level"] != "go":
            rec.append(f"Expedite or reroute deliveries to {d['city']}: weather is {w['level']} within 48 h.")
    return Out(summary=f"{len(low)} item(s) below reorder point; {late['n']} delayed shipment(s).", evidence=ev.items, findings=[f"{i['item_name']}, {i['name']}: {i['available_qty']} of {i['reorder_threshold']}" for i in low],
               missing=missing, recommendations=rec,
               options=[option(i["inventory_id"], f"{i['item_name']} at {i['name']}", f"{i['available_qty']} available, reorder at {i['reorder_threshold']}") for i in low[:8]] if len(low) > 1 else [])


def s3(cur, p, actor) -> Out:
    ev = E()
    if p.get("device_id"):
        d = device(cur, p["device_id"])
        r = replacement_options(cur, d)
        ev.add("Device position", f"{d['zone_label']}, floor {d['floor']}", "campus model", d["device_id"])
        for x in r["eligible"][:5]:
            ev.add(f"Eligible {x['device_id']}", f"{x['km']} km estimated" if x["remote"] else f"{x['metres']} m on campus", "campus model", x["device_id"])
        for x in r["excluded"][:5]:
            ev.add(f"Excluded {x['device_id']}", "; ".join(x["reasons"]), "medical_devices", x["device_id"])
        best = r["eligible"][:1]
        return Out(summary=f"Nearest eligible {d['device_type'].lower()}: {best[0]['device_id']}." if best else f"No eligible {d['device_type'].lower()} was found.", evidence=ev.items,
                   findings=[f"{x['device_id']}: {str(x.get('km')) + ' km' if x['remote'] else str(x['metres']) + ' m'}" for x in r["eligible"]], missing=["Campus distances are schematic; no tracking feed is connected"],
                   options=[option(x["device_id"], x["device_id"], (f"{x['km']} km, {x['hospital']} ({x['basis']})" if x["remote"] else f"{x['metres']} m on campus, {x['zone']}") + f", health {x['health_score']}") for x in r["eligible"][:6]] if len(r["eligible"]) > 1 else [],
                   data=r)
    h = _hospital(cur, p, actor)
    here = city_point(h["city"], h["state"])
    hubs = [((float(c["latitude"]), float(c["longitude"])), c) for c in rows(cur, "SELECT * FROM distribution_centers")]
    trips = routes([(pt, here) for pt, _ in hubs])
    dcs = sorted(({**trips[(pt, here)], "id": c["distribution_center_id"], "name": c["name"], "status": c["operational_status"]}
                  for pt, c in hubs), key=lambda x: x["km"])
    for c in dcs[:5]:
        ev.add(c["name"], f"{c['km']} km, about {c['eta_min']} min, {c['status']} ({c['basis']})", "distribution_centers", c["id"])
    missing = [] if all(c["basis"].startswith("road") for c in dcs) else ["Some distances are estimates (straight line x 1.25), not routed"]
    site_weather(ev, missing, h["city"], h["state"], 12, f"Weather at {h['city']}")
    return Out(summary=f"Nearest operational hub to {h['hospital_name']}: {next(c['name'] for c in dcs if c['status'] == 'Operational')}.", evidence=ev.items,
               findings=[f"{c['name']}: {c['km']} km" for c in dcs[:4]], missing=missing,
               options=[option(c["id"], c["name"], f"{c['km']} km, about {c['eta_min']} min, {c['status']} ({c['basis']})") for c in dcs[:5]], data={"hubs": dcs})


def visits_in_window(cur, hospital_id: str, hours: int = 72) -> list[dict]:
    return rows(cur, """SELECT s.*,p.city,p.state,p.first_name,p.last_name,p.assigned_nurse_id,p.acuity_level,p.hospital_id,n.full_name nurse_name,v.decision
        FROM therapy_sessions s JOIN patients p USING (patient_id) JOIN nurses n ON n.nurse_id=p.assigned_nurse_id LEFT JOIN cc_visit_decisions v USING (session_id)
        WHERE p.hospital_id=%s AND s.delivery_mode='Home visit' AND s.session_status='Scheduled' AND s.scheduled_datetime_utc BETWEEN NOW() AND NOW()+make_interval(hours=>%s)
        ORDER BY s.scheduled_datetime_utc""", (hospital_id, hours))


def s4(cur, p, actor) -> Out:
    h, ev = _hospital(cur, p, actor), E()
    try:
        fc = weather.forecast(*city_point(h["city"], h["state"]), p.get("preset"))
    except weather.WeatherUnavailable as exc:
        return Out(summary="Weather impact cannot be assessed.", missing=[str(exc)], evidence=[], findings=[], data={"available": False})
    w = weather.worst(fc, 24)
    ev.add("Weather source", fc["label"], "weather"); ev.add("Worst hour in 24 h", f"{w['level']} (risk {w['risk']}): {', '.join(w['reasons'])}", "weather")
    affected = [v for v in visits_in_window(cur, h["hospital_id"]) if (a := weather.at_time(fc, v["scheduled_datetime_utc"])) and a["level"] != "go"]
    ships = rows(cur, f"SELECT shipment_id,priority,shipment_status FROM logistics_shipments s WHERE {OPEN_SHIPMENT} AND destination_hospital_id=%s AND estimated_delivery_utc BETWEEN NOW() AND NOW()+INTERVAL '72 hours'", (h["hospital_id"],))
    ev.add("Home visits affected", len(affected), "therapy_sessions"); ev.add("Inbound shipments in the window", len(ships), "logistics_shipments")
    bad = w["level"] != "go"
    for v in affected[:6]:
        a = weather.at_time(fc, v["scheduled_datetime_utc"])
        ev.add(f"Visit {v['session_id']}", f"{v['scheduled_datetime_utc']:%Y-%m-%d %H:%M} UTC, acuity {v['acuity_level']}, weather {a['level']}: {', '.join(a['reasons'])}", "therapy_sessions", v["session_id"])
    return Out(summary=f"{h['city']}: {w['level']} at worst; {len(affected)} home visit(s) and {len(ships) if bad else 0} shipment(s) exposed.", evidence=ev.items, findings=w["reasons"],
               options=[option(v["session_id"], f"Visit {v['session_id']}", f"acuity {v['acuity_level']}, weather {weather.at_time(fc, v['scheduled_datetime_utc'])['level']}") for v in affected[:8]] if len(affected) > 1 else [],
               missing=["Risk thresholds are placeholders for clinical and safety leads to set"], recommendations=["Start weather-disruption response."] if bad else ["Proceed as planned."],
               data={"available": True, "source": fc["source"], "worst": w, "visits": [v["session_id"] for v in affected], "shipments": [s["shipment_id"] for s in ships]})


def s5(cur, p, actor) -> Out:
    if not p.get("run_id"):
        raise HTTPException(422, {"error": "Choose a workflow to explain."})
    run, ev = one(cur, "SELECT * FROM cc_workflow_runs WHERE run_id=%s", (p["run_id"],)), E()
    if not run:
        raise HTTPException(404, {"error": "Workflow not found."})
    steps = rows(cur, "SELECT agent_id,title,status,output FROM cc_agent_steps WHERE run_id=%s ORDER BY seq", (run["run_id"],))
    for s in steps:
        if s["output"]:
            ev.add(f"{s['agent_id']} {s['title']}", s["output"].get("summary", s["status"]), "cc_agent_steps", run["run_id"])
    for a in rows(cur, "SELECT title,status,decided_by,note FROM cc_approvals WHERE run_id=%s", (run["run_id"],)):
        ev.add(f"Decision: {a['title']}", f"{a['status']} by {a['decided_by']}" if a["decided_by"] else "waiting for a person", "cc_approvals")
    return Out(summary=f"{run['title']}: {len(steps)} recorded step(s), status {run['status'].replace('_', ' ')}.", evidence=ev.items, findings=[e["value"] for e in ev.items][:10])


def s6(cur, p, actor) -> Out:
    """Role-scoped operational snapshot used by the question interface."""
    ev, h = E(), scope_hospital(cur, actor)
    out = [c5(cur, {}, actor)]
    allowed = load_policy()["agents"].get(role_of(actor), [])
    for aid, fn in (("M6", m6), ("S2", s2), ("M3", m3), ("H2", h2), ("H3", h3)):
        if aid in allowed and not (role_of(actor) == "Nurse"):
            out.append(fn(cur, {}, actor))
    for o in out:
        ev.add("Status", o.summary, "agents")
    return Out(summary=" ".join(o.summary for o in out), evidence=ev.items, findings=[o.summary for o in out], recommendations=[r for o in out for r in o.recommendations][:5], data={"hospital_id": h})


def _a(*args, **kw) -> Agent:
    return Agent(*args, **kw)


NO_CLINICAL = "Never diagnoses, treats or changes a care plan."
AGENTS: dict[str, Agent] = {a.id: a for a in [
    _a("C1", "Request Routing Assistant", "SHARED", "hybrid", "Directs questions, alerts and events to the right CARE or DEVICE workflow.", ("text",), (), "Suggests a route; a person starts the workflow.", c1, tier='light', brief='Decide which workflow fits the request, including unusual wording the rules missed. If none fits well, rank the closest and set confidence low.'),
    _a("C2", "Workflow Coordinator", "SHARED", "rule-based", "Sequences the steps of a workflow and tracks it to closure.", (), ("cc_workflow_runs",), "Cannot skip an approval gate.", c2, reasoning=False),
    _a("C3", "Safety and Access Rules", "SHARED", "service", "Applies access, approval and safety policy to every step.", (), ("cc_approvals",), "Deterministic by design; no model is used.", c3, reasoning=False),
    _a("C4", "Case Information and History", "SHARED", "service", "Keeps case context and history available as work progresses.", ("run_id", "device_id", "patient_id"), ("cc_workflow_runs", "audit_log"), "Shows only records in the reader's scope.", c4, reasoning=False),
    _a("C5", "Human Review and Approval", "SHARED", "service", "Brings the right person in when a decision needs review.", (), ("cc_approvals",), "Deterministic by design; never decides.", c5, reasoning=False),
    _a("C6", "Activity and Decision Record", "SHARED", "service", "Records activities and decisions and checks the record is complete.", (), ("audit_log",), "Append only.", c6, reasoning=False),
    _a("H1", "Patient Risk Assessment", "CARE", "hybrid", "Builds a view of a patient's recorded risk signals.", ("patient_id",), ("patients", "risk_register", "therapy_sessions", "device_alarms"), NO_CLINICAL + " Priority comes from source records.", h1, tier='standard', brief="Interpret the recorded risk signals together: which combination most needs a clinician's review, and why. Keep the recorded priorities."),
    _a("H2", "Care Adherence Monitor", "CARE", "hybrid", "Monitors whether planned sessions are completed on time.", ("patient_id",), ("therapy_sessions",), NO_CLINICAL, h2, tier='light', brief='Explain the adherence pattern and which patients or sessions to recover first.'),
    _a("H3", "Home Device Issue Monitor", "CARE", "hybrid", "Connects patients with the status of their assigned devices.", ("patient_id",), ("device_patient_assignment", "medical_devices", "device_alarms"), "Reports; Biomedical decides.", h3, tier='light', brief='Say which device issue most affects patient care, and who should act on it.'),
    _a("H4", "Care Eligibility Checker", "CARE", "rule-based", "Checks whether a care action fits the patient's status and plan.", ("patient_id",), ("patients", "therapy_episodes"), "Pass or fail is deterministic.", h4, reasoning=False),
    _a("H5", "Care Action Coordinator", "CARE", "hybrid", "Combines the evidence and proposes the next appropriate action.", ("patient_id",), ("intervention_cases",), "A proposal is not an approval.", h5, uses=("H1", "H2", "H3", "H4"), tier='standard', brief='Weigh the H1-H4 results together, order the proposed actions, and name any conflict between them.'),
    _a("H6", "Nurse Matching and Scheduling", "CARE", "hybrid", "Finds suitable nurses by specialty, availability and capacity.", ("patient_id",), ("nurses", "nurse_patient_assignment"), "Only the Head Nurse can approve an assignment change.", h6, tier='standard', brief='Compare the eligible nurses for continuity of care, remaining capacity, shift and travel weather. The Head Nurse decides.'),
    _a("M1", "Device and Asset Identification", "DEVICE", "rule-based", "Creates a reliable view of a device and where it is.", ("device_id",), ("medical_devices", "device_patient_assignment"), "Read only.", m1, reasoning=False),
    _a("M2", "Device Health Monitor", "DEVICE", "hybrid", "Monitors device condition from telemetry and alarms.", ("device_id",), ("medical_devices", "device_alarms"), "Does not control devices.", m2, tier='light', brief='Interpret the telemetry and alarms: say whether the device looks safe to keep in use until service, and what to check first.'),
    _a("M3", "Recall and Software Update Checker", "DEVICE", "hybrid", "Checks whether devices are affected by recalls or firmware campaigns.", ("device_id",), ("recall_cases", "firmware_campaigns"), "Cannot close a recall.", m3, tier='standard', brief='Order the open recalls by patient exposure and severity, and flag label mismatches that need a check before acting.'),
    _a("M4", "Device Failure Risk Assessment", "DEVICE", "hybrid", "Ranks devices that need attention first.", ("device_id",), ("medical_devices", "device_alarms"), "Transparent placeholder weights, not a prediction.", m4, tier='light', brief='Explain which devices to inspect first. The score weights are placeholders, so weigh patient exposure as well.'),
    _a("M5", "Device Service Coordinator", "DEVICE", "hybrid", "Coordinates repair and replacement options.", ("device_id",), ("technician_master", "medical_devices"), "Cannot dispatch without approval.", m5, tier='standard', brief='Compare replacement devices and technicians on time to restore service, travel distance, workload and site weather.'),
    _a("M6", "Service Commitment and Evidence Tracker", "DEVICE", "hybrid", "Tracks service commitments and closing evidence.", ("ticket_id",), ("service_tickets", "cc_ticket_evidence"), "Closure is blocked until all evidence is recorded.", m6, tier='light', brief='Say which tickets to work first to avoid an SLA breach, and which closing evidence is missing.'),
    _a("S1", "Data Accuracy Checker", "SHARED", "hybrid", "Checks that information is complete and consistent before use.", (), ("all operational tables",), "Reports problems; never edits source data.", s1, tier='light', brief='Order the data problems by their effect on operational decisions that depend on them.'),
    _a("S2", "Supply and Delivery Support", "SHARED", "hybrid", "Shows stock cover and delivery problems.", (), ("inventory", "logistics_shipments", "patient_supply_plan"), "Cannot place an order.", s2, tier='standard', brief='Connect low stock, delayed deliveries, patient supply risk and destination weather; say what to replenish or expedite first.'),
    _a("S3", "Location and Route Support", "SHARED", "hybrid", "Provides location, distance and route context.", ("device_id",), ("medical_devices", "distribution_centers"), "Eligibility is checked before distance.", s3, tier='light', brief='Compare the hubs or replacement devices on road distance, drive time, operating status and site weather.'),
    _a("S4", "Disruption Response Support", "SHARED", "hybrid", "Links weather and disruptions to visits and shipments.", ("preset",), ("therapy_sessions", "logistics_shipments"), "Advice only.", s4, tier='standard', brief='Relate the forecast to the exposed visits and shipments, and say which exposures to act on first.'),
    _a("S5", "Decision Explanation Support", "SHARED", "hybrid", "Explains why a recommendation was produced.", ("run_id",), ("cc_agent_steps", "cc_approvals"), "Explains recorded evidence only.", s5, tier='light', brief='Explain in plain words why the workflow reached its recommendation, step by step, from the recorded steps.'),
    _a("S6", "Operations Information Assistant", "SHARED", "hybrid", "Answers operational questions from records in the reader's scope.", ("text",), ("agent outputs",), "Read only.", s6, tier='standard', brief='Summarise what needs attention first for this role, from the agent summaries.'),
]}
NURSE_VIEW = ("H2", "H3")  # agents that can look across one nurse's caseload
REQUIRED = {"C1": "text", "H1": "patient_id", "H4": "patient_id", "H5": "patient_id", "H6": "patient_id", "M1": "device_id", "M5": "device_id", "S5": "run_id"}


def authorise(cur, agent_id: str, actor: dict, params: Params) -> dict:
    """Role check, required input and record-level scope for an agent run requested by a person."""
    if agent_id not in AGENTS:
        raise HTTPException(404, {"error": "Agent not found."})
    if agent_id not in load_policy()["agents"].get(role_of(actor), []):
        raise HTTPException(403, {"error": "Your role is not authorised to use this agent."})
    p = params.model_dump(exclude_none=True)
    if p.get("nurse_id"):
        if agent_id not in NURSE_VIEW:
            raise HTTPException(422, {"error": f"{agent_id} does not take a nurse."})
        assert_nurse(cur, actor, p["nurse_id"])
    need = REQUIRED.get(agent_id)
    if need and not p.get(need):
        raise HTTPException(422, {"error": f"{agent_id} needs {need.replace('_id', '').replace('_', ' ')}."})
    if p.get("patient_id"):
        assert_patient(cur, actor, p["patient_id"])
    if p.get("device_id"):
        d = device(cur, p["device_id"])
        assert_hospital(cur, actor, d["hospital_id"])
        if role_of(actor) == "Nurse" and d["assigned_patient_id"]:
            assert_patient(cur, actor, d["assigned_patient_id"])
    if p.get("hospital_id"):
        assert_hospital(cur, actor, p["hospital_id"])
    if p.get("run_id"):
        from app.command.workflows import visible_run
        visible_run(cur, actor, p["run_id"])
    if p.get("ticket_id"):
        assert_hospital(cur, actor, scalar(cur, "SELECT hospital_id FROM service_tickets WHERE ticket_id=%s", (p["ticket_id"],)))
    return p

