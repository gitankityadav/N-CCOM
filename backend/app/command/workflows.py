"""Workflow engine: ordered agent steps, human gates and transactional actions.

Every step is persisted when it starts and again when it ends, so the timeline a user sees is the real execution
state. A run stops at each gate until an authorised person decides; the approved action then runs in a single
database transaction that also writes its audit records.
"""
from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

import psycopg
from fastapi import HTTPException
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
import json

from app.command import agents as ag, ai, weather
from app.command.agents import AGENTS, E, Out
from app.command.core import (
    OPEN_SHIPMENT, assert_hospital, assert_patient, audit, city_point, device, devices, home_zone, new_id, notify, one,
    replacement_options, road_estimate, role_of, routes, rows, scalar, scope_hospital, technician_options, utcnow,
)
from app.database import get_db_pool
from app.permissions import actor_label, load_policy

log = logging.getLogger("care_compass.workflows")
_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="workflow")
dumps = lambda v: Jsonb(v, dumps=lambda x: json.dumps(x, default=str))  # noqa: E731


@dataclass(frozen=True)
class Step:
    agent: str
    title: str
    fn: Callable[[Any, dict], Out]
    reason: bool = False


@dataclass(frozen=True)
class Gate:
    gate: str
    title: str
    build: Callable[[Any, dict], dict]           # returns the proposal shown to the approver
    when: Callable[[dict], bool] = lambda ctx: True


@dataclass(frozen=True)
class Action:
    title: str
    fn: Callable[[Any, dict, dict], Out]         # (cursor, context, approver) in one transaction
    when: Callable[[dict], bool] = lambda ctx: True


def _agent(aid: str, *keys: str):
    """Run a registered agent with selected context keys."""
    return lambda cur, ctx: AGENTS[aid].fn(cur, {k: ctx[k] for k in keys if ctx.get(k)}, ag.SYSTEM)


# ------------------------------------------------------------------ shared steps
def _route(wf: str):
    def fn(cur, ctx):
        ev = E()
        ev.add("Event", ctx["title"], "event intake"); ev.add("Workflow", wf, "routing rules"); ev.add("Reported by", ctx["started_role"], "session")
        return Out(summary=f"Accepted and routed to {len(ag.ROUTE_AGENTS[wf].split())} agents.", evidence=ev.items, findings=[f"Agents needed: {ag.ROUTE_AGENTS[wf]}"])
    return fn


def _impact(cur, ctx):
    d, ev = device(cur, ctx["device_id"]), E()
    ev.add("Facility", d["hospital_name"], "hospitals", d["hospital_id"])
    ctx.update(hospital_id=d["hospital_id"], patient_id=d["assigned_patient_id"])
    if not d["assigned_patient_id"]:
        ev.add("Patients using the device", 0, "device_patient_assignment", d["device_id"])
        return Out(summary="No patient is using this device.", evidence=ev.items, findings=["No bedside hand-over is needed"])
    p = one(cur, "SELECT patient_id,acuity_level,discharge_status,assigned_nurse_id FROM patients WHERE patient_id=%s", (d["assigned_patient_id"],))
    ctx.update(nurse_id=p["assigned_nurse_id"], acuity=p["acuity_level"])
    ev.add("Patient using the device", p["patient_id"], "device_patient_assignment", d["device_assignment_id"])
    ev.add("Recorded acuity", p["acuity_level"], "patients", p["patient_id"]); ev.add("Care status", p["discharge_status"], "patients", p["patient_id"])
    return Out(summary=f"One patient affected, recorded acuity {p['acuity_level'].lower()}.", evidence=ev.items, findings=[f"{p['patient_id']} depends on this device", f"Responsible nurse {p['assigned_nurse_id']}"])


def _options(cur, ctx):
    d = device(cur, ctx["device_id"])
    out = AGENTS["S3"].fn(cur, {"device_id": d["device_id"]}, ag.SYSTEM)
    ctx["replacements"] = out.data["eligible"]
    return out


def _service(cur, ctx):
    out = AGENTS["M5"].fn(cur, {"device_id": ctx["device_id"]}, ag.SYSTEM)
    ctx["technicians"] = out.data["technicians"]
    return out


def _device_plan(cur, ctx):
    ev, needs = E(), bool(ctx.get("patient_id"))
    reps, techs = ctx["replacements"], ctx["technicians"]
    ev.add("Patient depends on the device", needs, "impact step"); ev.add("Eligible replacements", len(reps), "S3"); ev.add("Technicians free", len(techs), "M5")
    if ctx.get("severity"):
        ev.add("Reported severity", ctx["severity"], "event intake")
    rec = []
    if needs and reps:
        rec.append(f"Replace with {reps[0]['device_id']} from {reps[0]['zone'] if not reps[0]['remote'] else reps[0]['hospital']}, then repair.")
    elif needs:
        rec.append("No eligible replacement: keep clinical supervision in place and escalate for a loan device.")
    rec.append(f"Assign {techs[0]['technician_id']} ({techs[0]['specialization']})." if techs else "Escalate to the vendor: no technician is free.")
    ctx["plan"] = " ".join(rec)
    return Out(summary=ctx["plan"], evidence=ev.items, findings=["Repair only leaves the patient without the device" if needs else "Repair only is sufficient"], recommendations=rec,
               missing=["Clinical suitability of the replacement must be confirmed by the care team"] if needs else [])


# ------------------------------------------------------------------ device writes
def open_ticket(cur, actor, d: dict, *, alarm_type: str, severity: str, technician_id: str, note: str) -> dict:
    """Create the alarm, ticket, history and an open work order for a device, and withdraw it from use."""
    if d["open_ticket_id"]:
        raise HTTPException(409, {"error": f"{d['device_id']} already has open ticket {d['open_ticket_id']}."})
    alarm, ticket, order, now = new_id("ALM"), new_id("TKT"), new_id("WO"), utcnow()
    hours = {"Critical": 4, "High": 8}.get(severity, 24)
    cur.execute("SET CONSTRAINTS ALL DEFERRED")
    cur.execute("INSERT INTO device_alarms VALUES (%s,%s,%s,%s,%s,%s,'Acknowledged',%s,NULL)", (alarm, d["device_id"], d["hospital_id"], now, alarm_type, severity, ticket))
    cur.execute("INSERT INTO service_tickets VALUES (%s,%s,%s,%s,%s,%s,'Assigned',%s,%s,NULL)", (ticket, d["device_id"], alarm, d["hospital_id"], now, "P1" if severity == "Critical" else "P2", technician_id, hours))
    cur.execute("INSERT INTO work_orders(work_order_id,ticket_id,technician_id,status,created_date_utc) VALUES (%s,%s,%s,'Open',%s)", (order, ticket, technician_id, now))
    for i, status in enumerate(("Identified", "Assigned")):
        cur.execute("INSERT INTO ticket_status_history VALUES (%s,%s,%s,%s,%s,NULL)", (new_id("TSE"), ticket, status, now + timedelta(milliseconds=i), technician_id))
    cur.execute("UPDATE technician_master SET current_workload=current_workload+1 WHERE technician_id=%s", (technician_id,))
    audit(cur, actor, "service_tickets", ticket, "TICKET_OPENED", {}, {"device_id": d["device_id"], "technician_id": technician_id, "sla_hours": hours, "note": note})
    return {"alarm_id": alarm, "ticket_id": ticket, "work_order_id": order, "sla_hours": hours}


def set_device(cur, actor, d: dict, status: str, zone: str) -> None:
    cur.execute("UPDATE medical_devices SET operational_status=%s WHERE device_id=%s", (status, d["device_id"]))
    place(cur, actor, d["device_id"], zone)
    audit(cur, actor, "medical_devices", d["device_id"], "DEVICE_STATUS_CHANGED", {"status": d["operational_status"], "zone": d["zone"]}, {"status": status, "zone": zone})


def place(cur, actor, device_id: str, zone: str) -> None:
    cur.execute("""INSERT INTO cc_device_placement(device_id,zone,updated_by) VALUES (%s,%s,%s)
        ON CONFLICT (device_id) DO UPDATE SET zone=EXCLUDED.zone,updated_by=EXCLUDED.updated_by,updated_at=NOW()""", (device_id, zone, actor_label(actor)))


def release_from_patient(cur, actor, d: dict, reason: str) -> list[str]:
    cur.execute("UPDATE device_patient_assignment SET active_status=FALSE,returned_datetime_utc=NOW() WHERE device_id=%s AND active_status RETURNING device_assignment_id,patient_id", (d["device_id"],))
    ended = cur.fetchall()
    for a in ended:
        audit(cur, actor, "device_patient_assignment", a["device_assignment_id"], "DEVICE_RETURNED", {"active": True}, {"active": False, "reason": reason})
    return [a["device_assignment_id"] for a in ended]


def assign_to_patient(cur, actor, device_id: str, patient_id: str, reason: str, zone: str) -> str:
    """Lock and re-check the device at the moment of assignment, so a stale recommendation cannot be executed."""
    cur.execute("SELECT 1 FROM medical_devices WHERE device_id=%s FOR UPDATE", (device_id,))
    r = device(cur, device_id)
    if not r["available"]:
        raise HTTPException(409, {"error": f"{device_id} is no longer available: {r['blocks'][0]}."})
    pt = one(cur, "SELECT hospital_id FROM patients WHERE patient_id=%s", (patient_id,))
    aid = new_id("DPA")
    if r["hospital_id"] != pt["hospital_id"]:
        cur.execute("UPDATE medical_devices SET hospital_id=%s WHERE device_id=%s", (pt["hospital_id"], device_id))
        audit(cur, actor, "medical_devices", device_id, "DEVICE_LOANED", {"hospital_id": r["hospital_id"]}, {"hospital_id": pt["hospital_id"]})
    cur.execute("INSERT INTO device_patient_assignment VALUES (%s,%s,%s,%s,NOW(),NULL,TRUE,%s,NULL)", (aid, device_id, patient_id, pt["hospital_id"], reason))
    place(cur, actor, device_id, zone)
    audit(cur, actor, "device_patient_assignment", aid, "DEVICE_ASSIGNED", {}, {"device_id": device_id, "patient_id": patient_id, "reason": reason})
    return aid


def _pick(ctx: dict, key: str, field: str, value: str | None) -> dict | None:
    """An approver may choose only among the options the agents verified."""
    if not value:
        return None
    found = next((x for x in ctx.get(key, []) if x[field] == value), None)
    if not found:
        raise HTTPException(422, {"error": "Choose one of the verified options."})
    return found


def _plan_proposal(cur, ctx):
    return {"summary": ctx["plan"], "fields": [
        *([{"name": "replacement_id", "label": "Replacement device", "options": [
            {"value": r["device_id"], "label": f"{r['device_id']} · {r['hospital'] if r['remote'] else r['zone']} · health {r['health_score']}"} for r in ctx["replacements"]] + [{"value": "", "label": "No replacement"}],
            "default": ctx["replacements"][0]["device_id"] if ctx["replacements"] else ""}] if ctx.get("patient_id") else []),
        {"name": "technician_id", "label": "Technician", "required": True, "options": [
            {"value": t["technician_id"], "label": f"{t['technician_id']} · {t['specialization']} · workload {t['workload']}"} for t in ctx["technicians"]],
         "default": ctx["technicians"][0]["technician_id"] if ctx["technicians"] else ""}],
        "effects": ["Withdraw the device from use", "Open a service ticket and work order", *(["Assign the replacement to the patient after bedside confirmation"] if ctx.get("patient_id") else [])]}


def _failure_withdraw(cur, ctx, actor):
    choice = ctx["choice"]
    tech = _pick(ctx, "technicians", "technician_id", choice.get("technician_id"))
    if not tech:
        raise HTTPException(422, {"error": "Choose a technician."})
    rep = _pick(ctx, "replacements", "device_id", choice.get("replacement_id"))
    d = device(cur, ctx["device_id"])
    ctx["bed_zone"] = d["zone"] if d["zone"].endswith(":bed") else f"{d['location_unit']}:bed"
    ids = open_ticket(cur, actor, d, alarm_type=ctx["failure_type"], severity=ctx["severity"], technician_id=tech["technician_id"], note=ctx.get("description", ""))
    set_device(cur, actor, d, "Maintenance", "WORKSHOP" if not (ctx.get("patient_id") and rep) else d["zone"])
    ctx.update(ids=ids, replacement=rep, technician=tech)
    notify(cur, "Vendor Service Manager", "high" if ctx["severity"] == "Critical" else "medium", f"Work order {ids['work_order_id']}", f"{d['device_type']} {d['device_id']} at {d['hospital_name']}; SLA {ids['sla_hours']} h.", screen="work-orders", run_id=ctx["run_id"])
    ev = E()
    for k, v in ids.items():
        ev.add(k.replace("_", " "), v, "service_tickets", ids["ticket_id"])
    return Out(summary=f"{d['device_id']} withdrawn; ticket {ids['ticket_id']} opened with an {ids['sla_hours']}-hour SLA.", evidence=ev.items, findings=[f"Technician {tech['technician_id']} assigned"])


def _needs_bedside(ctx):
    return bool(ctx.get("patient_id") and ctx.get("replacement"))


def _bedside_proposal(cur, ctx):
    r = ctx["replacement"]
    return {"summary": f"Confirm that {r['device_id']} is at the bedside and working for {ctx['patient_id']} before {ctx['device_id']} is removed.", "fields": [],
            "effects": [f"Link {r['device_id']} to {ctx['patient_id']}", f"Return {ctx['device_id']}"], "checklist": ["Right patient", "Device powers on and passes self-test", "Previous device disconnected safely"]}


def _bedside_swap(cur, ctx, actor):
    old, rep = device(cur, ctx["device_id"]), ctx["replacement"]
    ended = release_from_patient(cur, actor, old, ctx["workflow"])
    aid = assign_to_patient(cur, actor, rep["device_id"], ctx["patient_id"], f"Replacement for {old['device_id']}", ctx.get("bed_zone") or f"{old['location_unit']}:bed")
    place(cur, actor, old["device_id"], "QUARANTINE" if ctx["workflow"] == "DEVICE_RECALL" else "WORKSHOP")
    ev = E()
    ev.add("New assignment", aid, "device_patient_assignment", aid)
    for x in ended:
        ev.add("Ended assignment", x, "device_patient_assignment", x)
    ev.add("Removed device", old["device_id"], "medical_devices", old["device_id"])
    return Out(summary=f"{rep['device_id']} is linked to {ctx['patient_id']}; {old['device_id']} moved to {'quarantine' if ctx['workflow'] == 'DEVICE_RECALL' else 'the workshop'}.", evidence=ev.items)


def _track(cur, ctx):
    return AGENTS["M6"].fn(cur, {"ticket_id": ctx["ids"]["ticket_id"]}, ag.SYSTEM)


def _record(cur, ctx):
    n = scalar(cur, "SELECT count(*) FROM audit_log WHERE event_datetime_utc>=%s AND scenario_id='CMD'", (ctx["started_at"],))
    ev = E()
    ev.add("Audit records since start", n, "audit_log"); ev.add("Workflow", ctx["run_id"], "cc_workflow_runs", ctx["run_id"])
    return Out(summary="Execution history recorded.", evidence=ev.items, findings=["Every decision carries the name and role of the person who made it"])


# ------------------------------------------------------------------ recall
def _recall_match(cur, ctx):
    r = one(cur, "SELECT * FROM recall_cases WHERE recall_case_id=%s", (ctx["recall_case_id"],))
    d, ev = device(cur, r["device_id"]), E()
    ctx.update(device_id=d["device_id"], recall={k: r[k] for k in ("recall_case_id", "severity", "recommended_action", "status", "manufacturer", "model")}, severity=r["severity"] if r["severity"] in ("Critical", "High") else "Medium", failure_type="Device recall")
    ev.add("Recall case", r["recall_case_id"], "recall_cases", r["recall_case_id"]); ev.add("Severity", r["severity"], "recall_cases", r["recall_case_id"])
    ev.add("Manufacturer action", r["recommended_action"], "recall_cases", r["recall_case_id"]); ev.add("Affected device", d["device_id"], "medical_devices", d["device_id"])
    return Out(summary=f"{r['recall_case_id']} affects {d['device_type'].lower()} {d['device_id']}.", evidence=ev.items, findings=[r["recommended_action"]])


def _recall_data(cur, ctx):
    d, r, ev = device(cur, ctx["device_id"]), ctx["recall"], E()
    same = (r["manufacturer"], r["model"]) == (d["manufacturer"], d["model"])
    ev.add("Recall label", f"{r['manufacturer']} {r['model']}", "recall_cases", r["recall_case_id"]); ev.add("Device record", f"{d['manufacturer']} {d['model']}", "medical_devices", d["device_id"])
    return Out(summary="Recall and device records agree." if same else "Labels differ; matched by device id. Verify the device label before removal.", evidence=ev.items, missing=[] if same else ["A physical label check"])


def _recall_withdraw(cur, ctx, actor):
    out = _failure_withdraw(cur, ctx, actor)
    d = device(cur, ctx["device_id"])
    if not (ctx.get("patient_id") and ctx.get("replacement")):
        place(cur, actor, d["device_id"], "QUARANTINE")
    cur.execute("UPDATE recall_cases SET status='In Progress' WHERE recall_case_id=%s", (ctx["recall_case_id"],))
    audit(cur, actor, "recall_cases", ctx["recall_case_id"], "RECALL_RESPONSE_STARTED", {"status": ctx["recall"]["status"]}, {"status": "In Progress"})
    if ctx.get("patient_id"):
        ep = one(cur, "SELECT therapy_episode_id FROM therapy_episodes WHERE patient_id=%s ORDER BY (status='Active') DESC LIMIT 1", (ctx["patient_id"],))
        rid = new_id("RSK")
        cur.execute("INSERT INTO risk_register VALUES (%s,%s,%s,'Device recall',%s,'Open',NOW(),NULL)", (rid, ctx["patient_id"], d["hospital_id"], ctx["severity"]))
        audit(cur, actor, "risk_register", rid, "RISK_RECORDED", {}, {"patient_id": ctx["patient_id"], "recall": ctx["recall_case_id"]})
        if ep:
            iid = new_id("INT")
            cur.execute("INSERT INTO intervention_cases VALUES (%s,%s,%s,%s,'Device recall patient safety intervention',%s,'Open',NOW(),NULL)", (iid, ctx["patient_id"], ep["therapy_episode_id"], ctx["nurse_id"], ctx["severity"]))
            audit(cur, actor, "intervention_cases", iid, "INTERVENTION_OPENED", {}, {"patient_id": ctx["patient_id"]})
    return out


# ------------------------------------------------------------------ weather
def _wx_fetch(cur, ctx):
    h = one(cur, "SELECT * FROM hospitals WHERE hospital_id=%s", (ctx["hospital_id"],))
    fc = weather.forecast(*city_point(h["city"], h["state"]), ctx.get("preset"))
    w, ev = weather.worst(fc, 48), E()
    ctx.update(city=h["city"], state=h["state"], wx={"source": fc["source"], "label": fc["label"], "worst": w})
    ev.add("Source", fc["label"], "weather"); ev.add("Worst risk in 48 h", w["risk"], "weather"); ev.add("Drivers", ", ".join(w["reasons"]), "weather"); ev.add("Advice level", w["level"], "weather")
    return Out(summary=f"{h['city']}: {w['level']}, risk {w['risk']} of 100.", evidence=ev.items, findings=w["reasons"], missing=[] if fc["source"] != "demonstration" else ["This is a demonstration preset, not live weather"])


def _wx_area(cur, ctx):
    here, ev = city_point(ctx["city"], ctx["state"]), E()
    near = []
    for h in rows(cur, "SELECT hospital_id,hospital_name,city,state FROM hospitals"):
        pt = city_point(h["city"], h["state"])
        if pt and (km := road_estimate(here, pt)["km"]) <= 120:
            near.append({**h, "km": km})
    near.sort(key=lambda h: (h["km"], h["hospital_id"]))
    ctx["area"] = near
    for h in near[:8]:
        ev.add(h["hospital_name"], f"{h['km']} km", "hospitals", h["hospital_id"])
    return Out(summary=f"{len(near)} hospital(s) within 120 km.", evidence=ev.items, findings=[h["hospital_name"] for h in near[:8]], missing=["Radius around the city centre; not an official warning polygon"])


def _wx_ships(cur, ctx):
    ids, ev = [h["hospital_id"] for h in ctx["area"]], E()
    ships = rows(cur, f"""SELECT s.shipment_id,s.item_description,s.supply_category,s.quantity,s.priority,s.shipment_status,s.estimated_delivery_utc,s.destination_hospital_id,s.distribution_center_id,d.name dc_name,d.latitude,d.longitude
        FROM logistics_shipments s JOIN distribution_centers d USING (distribution_center_id) WHERE {OPEN_SHIPMENT} AND s.destination_hospital_id=ANY(%s)
        AND s.estimated_delivery_utc BETWEEN NOW()-INTERVAL '6 hours' AND NOW()+INTERVAL '72 hours' ORDER BY CASE priority WHEN 'Critical' THEN 0 WHEN 'Urgent' THEN 1 ELSE 2 END,estimated_delivery_utc LIMIT 25""", (ids,))
    dest = city_point(ctx["city"], ctx["state"])
    hubs = rows(cur, "SELECT * FROM distribution_centers WHERE operational_status='Operational'")
    plan = []
    pt = lambda r: (float(r["latitude"]), float(r["longitude"]))  # noqa: E731
    trips = routes([(pt(h), dest) for h in hubs] + [(pt(s), dest) for s in ships])
    for s in ships:
        alt = min(((trips[(pt(h), dest)], h) for h in hubs if h["distribution_center_id"] != s["distribution_center_id"]), key=lambda x: x[0]["km"])
        now_km = trips[(pt(s), dest)]["km"]
        stock = one(cur, "SELECT available_qty FROM inventory WHERE distribution_center_id=%s AND item_name=%s", (alt[1]["distribution_center_id"], s["supply_category"]))
        movable = s["shipment_status"] in ("At Distribution Center", "Delayed", "Exception") and bool(stock and stock["available_qty"] >= s["quantity"])
        plan.append({"shipment_id": s["shipment_id"], "item": s["supply_category"], "quantity": s["quantity"], "priority": s["priority"], "status": s["shipment_status"], "from": s["dc_name"], "from_id": s["distribution_center_id"], "km_now": now_km,
                     "alt_id": alt[1]["distribution_center_id"], "alt": alt[1]["name"], "alt_km": alt[0]["km"], "alt_eta_min": alt[0]["eta_min"], "alt_stock": stock and stock["available_qty"], "action": "reroute" if movable else "hold and notify"})
    ctx["ships"] = plan
    for x in plan[:10]:
        ev.add(x["shipment_id"], f"{x['priority']}, {x['status']}, {x['action']}", "logistics_shipments", x["shipment_id"])
    if not plan:
        ev.add("Shipments in the window", 0, "logistics_shipments")
    n = sum(x["action"] == "reroute" for x in plan)
    return Out(summary=f"{len(plan)} shipment(s) exposed; {n} can move to another hub with stock.", evidence=ev.items, findings=[f"{x['shipment_id']}: {x['action']}" for x in plan[:8]], missing=["Distances are " + ("road routes without live traffic" if all(t["basis"].startswith("road") for t in trips.values()) else "partly straight-line estimates") + "; drive times exclude weather delays"])


def _wx_visits(cur, ctx):
    ev, out = E(), []
    for v in ag.visits_in_window(cur, ctx["hospital_id"]):
        pt = ag.zone_point(v["city"], v["state"], home_zone(v["patient_id"]))
        try:
            a = weather.at_time(weather.forecast(*pt, ctx.get("preset")), v["scheduled_datetime_utc"]) if pt else None
        except weather.WeatherUnavailable:
            a = None
        if a and a["level"] != "go":
            out.append({"session_id": v["session_id"], "patient_id": v["patient_id"], "nurse_id": v["assigned_nurse_id"], "at": v["scheduled_datetime_utc"].isoformat(), "acuity": v["acuity_level"], "risk": a["risk"], "level": a["level"],
                        "action": "Person must decide" if v["acuity_level"] in ("Critical", "High") else "Remote" if a["level"] == "no-go" else "Move 24 h"})
    ctx["visits"] = out
    for v in out[:12]:
        ev.add(v["session_id"], f"risk {v['risk']}, acuity {v['acuity']}, proposed: {v['action']}", "therapy_sessions", v["session_id"])
    if not out:
        ev.add("Home visits exposed", 0, "therapy_sessions")
    return Out(summary=f"{len(out)} home visit(s) exposed.", evidence=ev.items, findings=[f"{v['session_id']}: {v['action']}" for v in out[:8]], recommendations=["Higher-acuity visits always go to a person."] if out else [])


def _wx_plan(cur, ctx):
    ev = E()
    re = [s for s in ctx["ships"] if s["action"] == "reroute"]
    ev.add("Weather", ctx["wx"]["worst"]["level"], "weather"); ev.add("Shipments to reroute", len(re), "S2"); ev.add("Shipments to hold", len(ctx["ships"]) - len(re), "S2"); ev.add("Visits to change", len(ctx["visits"]), "H2")
    ctx["plan"] = f"Reroute {len(re)} shipment(s), notify on {len(ctx['ships']) - len(re)}, and review {len(ctx['visits'])} home visit(s)."
    return Out(summary=ctx["plan"], evidence=ev.items, recommendations=[ctx["plan"]], findings=["Alternative: keep the current plan and accept the delay", "Alternative: reroute critical shipments only"])


def _wx_ship_proposal(cur, ctx):
    return {"summary": f"{len(ctx['ships'])} shipment(s) into the affected area.", "table": ctx["ships"], "effects": ["Change the distribution centre of rerouted shipments", "Move reserved stock between hubs", "Record shipment events and a resilience alert"],
            "fields": [{"name": "strategy", "label": "Plan", "required": True, "default": "all", "options": [{"value": "all", "label": "Reroute every shipment that can move"}, {"value": "critical", "label": "Reroute critical shipments only"}, {"value": "none", "label": "Keep routes, notify only"}]}]}


def _wx_ship_action(cur, ctx, actor):
    strategy, moved, ev = ctx["choice"].get("strategy"), 0, E()
    if strategy not in ("all", "critical", "none"):
        raise HTTPException(422, {"error": "Choose a plan."})
    for s in ctx["ships"]:
        if s["action"] != "reroute" or strategy == "none" or (strategy == "critical" and s["priority"] != "Critical"):
            continue
        row = one(cur, "SELECT * FROM logistics_shipments WHERE shipment_id=%s FOR UPDATE", (s["shipment_id"],))
        if row["distribution_center_id"] != s["from_id"] or row["shipment_status"] == "Delivered":
            continue
        cur.execute("UPDATE inventory SET reserved_qty=reserved_qty+%s,available_qty=available_qty-%s WHERE distribution_center_id=%s AND item_name=%s AND available_qty>=%s RETURNING inventory_id", (s["quantity"], s["quantity"], s["alt_id"], s["item"], s["quantity"]))
        if not cur.fetchone():
            continue
        cur.execute("UPDATE logistics_shipments SET distribution_center_id=%s,shipment_status='In Transit',estimated_delivery_utc=NOW()+make_interval(mins=>%s) WHERE shipment_id=%s", (s["alt_id"], s["alt_eta_min"] + 120, s["shipment_id"]))
        cur.execute("INSERT INTO shipment_events VALUES (%s,%s,'Rerouted',NOW(),%s,NULL)", (new_id("EVT"), s["shipment_id"], actor_label(actor)))
        audit(cur, actor, "logistics_shipments", s["shipment_id"], "SHIPMENT_REROUTED", {"distribution_center_id": s["from_id"]}, {"distribution_center_id": s["alt_id"]})
        ev.add(s["shipment_id"], f"{s['from']} to {s['alt']}", "logistics_shipments", s["shipment_id"])
        moved += 1
    alert, w = new_id("ALT"), ctx["wx"]["worst"]
    h = one(cur, "SELECT * FROM hospitals WHERE hospital_id=%s", (ctx["hospital_id"],))
    cur.execute("""INSERT INTO resilience_alerts VALUES (%s,%s,'Severe Weather',%s,'Active',%s,%s,%s,%s,%s,NOW(),NOW()+INTERVAL '48 hours',%s,%s,NULL,%s,TRUE,NULL)""",
                (alert, h["hospital_id"], "High" if w["level"] == "no-go" else "Moderate", f"Weather disruption - {h['city']}", f"{ctx['wx']['label']}: {', '.join(w['reasons'])}.", h["city"], h["state"], h["zip_code"], w["risk"] / 4, len(ctx["visits"]), ctx["plan"]))
    audit(cur, actor, "resilience_alerts", alert, "ALERT_RAISED", {}, {"hospital_id": h["hospital_id"], "level": w["level"]})
    ev.add("Resilience alert", alert, "resilience_alerts", alert)
    return Out(summary=f"{moved} shipment(s) rerouted; alert {alert} raised.", evidence=ev.items)


def _wx_visit_proposal(cur, ctx):
    return {"summary": f"{len(ctx['visits'])} home visit(s) fall in unsafe or cautionary weather.", "table": ctx["visits"], "effects": ["Change delivery mode or time on the selected visits", "Notify each nurse"],
            "fields": [{"name": "strategy", "label": "Plan", "required": True, "default": "proposed", "options": [{"value": "proposed", "label": "Apply the proposed change to routine visits; leave higher acuity for me"}, {"value": "defer", "label": "Move all affected visits by 24 hours"}, {"value": "keep", "label": "Keep all visits"}]}]}


def _wx_visit_action(cur, ctx, actor):
    strategy, n, ev = ctx["choice"].get("strategy"), 0, E()
    if strategy not in ("proposed", "defer", "keep"):
        raise HTTPException(422, {"error": "Choose a plan."})
    for v in ctx["visits"]:
        decision = "keep" if strategy == "keep" else "defer" if strategy == "defer" or v["action"] == "Move 24 h" else "remote" if v["action"] == "Remote" else None
        if decision:
            decide_visit(cur, actor, v["session_id"], decision, {"risk": v["risk"], "level": v["level"], "source": ctx["wx"]["source"]})
            ev.add(v["session_id"], decision, "therapy_sessions", v["session_id"]); n += 1
    left = len(ctx["visits"]) - n
    return Out(summary=f"{n} visit decision(s) recorded; {left} left for individual review.", evidence=ev.items, missing=[f"{left} higher-acuity visit(s) need an individual decision"] if left else [])


def decide_visit(cur, actor, session_id: str, decision: str, wx: dict | None) -> dict:
    s = one(cur, "SELECT * FROM therapy_sessions WHERE session_id=%s FOR UPDATE", (session_id,))
    if not s or s["session_status"] != "Scheduled":
        raise HTTPException(409, {"error": "This visit is no longer scheduled."})
    change = {"keep": "session_status=session_status", "remote": "delivery_mode='Remote'", "defer": "scheduled_datetime_utc=scheduled_datetime_utc+INTERVAL '24 hours'"}[decision]
    cur.execute(f"UPDATE therapy_sessions SET {change} WHERE session_id=%s RETURNING *", (session_id,))
    after = cur.fetchone()
    cur.execute("INSERT INTO cc_visit_decisions(session_id,decision,weather,decided_by) VALUES (%s,%s,%s,%s) ON CONFLICT (session_id) DO UPDATE SET decision=EXCLUDED.decision,weather=EXCLUDED.weather,decided_by=EXCLUDED.decided_by,decided_at=NOW()", (session_id, decision, dumps(wx), actor_label(actor)))
    audit(cur, actor, "therapy_sessions", session_id, f"VISIT_{decision.upper()}", {"mode": s["delivery_mode"], "at": s["scheduled_datetime_utc"]}, {"mode": after["delivery_mode"], "at": after["scheduled_datetime_utc"], "weather": wx})
    p = one(cur, "SELECT hospital_id,assigned_nurse_id FROM patients WHERE patient_id=%s", (s["patient_id"],))
    if decision != "keep":
        notify(cur, "Nurse", "medium", f"Visit {session_id} changed", f"{s['patient_id']}: {'now remote' if decision == 'remote' else 'moved by 24 hours'}.", hospital_id=p["hospital_id"], nurse_id=p["assigned_nurse_id"], screen="my-shift")
    return after


# ------------------------------------------------------------------ missed therapy
def _mt_detect(cur, ctx):
    s = one(cur, "SELECT * FROM therapy_sessions WHERE session_id=%s", (ctx["session_id"],))
    ctx.update(patient_id=s["patient_id"], episode_id=s["therapy_episode_id"], mode=s["delivery_mode"], missed_at=s["scheduled_datetime_utc"].isoformat())
    out = AGENTS["H2"].fn(cur, {"patient_id": s["patient_id"]}, ag.SYSTEM)
    out.summary = f"{s['delivery_mode']} session missed on {s['scheduled_datetime_utc']:%d %b}. {out.summary}"
    return out


def _mt_elig(cur, ctx):
    out = AGENTS["H4"].fn(cur, {"patient_id": ctx["patient_id"]}, ag.SYSTEM)
    if not out.data["eligible"]:
        raise HTTPException(409, {"error": f"Stopped by H4. {out.summary}"})
    return out


def _mt_match(cur, ctx):
    out = AGENTS["H6"].fn(cur, {"patient_id": ctx["patient_id"]}, ag.SYSTEM)
    keep = ("nurse_id", "nurse_name", "shift", "remaining_capacity", "is_current_assignment", "reasons")
    ctx.update(specialty=out.data["specialty"], nurses=[{k: c[k] for k in keep} for c in out.data["candidates"]])
    current = scalar(cur, "SELECT assigned_nurse_id FROM patients WHERE patient_id=%s", (ctx["patient_id"],))
    ctx["current_nurse"] = current
    active = scalar(cur, "SELECT employment_status FROM nurses WHERE nurse_id=%s", (current,)) == "Active"
    if active and not any(n["nurse_id"] == current for n in ctx["nurses"]):  # already caring for this patient: capacity does not exclude them
        n = one(cur, "SELECT nurse_id,full_name nurse_name,shift,0 remaining_capacity FROM nurses WHERE nurse_id=%s", (current,))
        ctx["nurses"].insert(0, {**n, "is_current_assignment": True, "reasons": ["already assigned to this patient"]})
    if not ctx["nurses"]:
        raise HTTPException(409, {"error": "Stopped by H6. No eligible nurse at this hospital; escalate to the Head Nurse."})
    return out


def _mt_place(cur, ctx):
    p, ev = one(cur, "SELECT city,state,patient_id FROM patients WHERE patient_id=%s", (ctx["patient_id"],)), E()
    z = home_zone(p["patient_id"])
    ev.add("Home zone", z, "synthetic zone", p["patient_id"]); ev.add("Delivery mode", ctx["mode"], "therapy_sessions", ctx["session_id"])
    return Out(summary=f"{ctx['mode']}; {z} zone.", evidence=ev.items, missing=["Nurse positions are not tracked, so travel time cannot rank nurses"])


def _mt_plan(cur, ctx):
    ev, top = E(), ctx["nurses"][0]
    ev.add("Recommended nurse", top["nurse_id"], "H6", top["nurse_id"]); ev.add("Continuity of care", top["is_current_assignment"], "H6"); ev.add("Session", ctx["session_id"], "therapy_sessions", ctx["session_id"])
    ctx["plan"] = f"Rebook within 24 hours with {'the current nurse' if top['is_current_assignment'] else top['nurse_id']} and open a follow-up case."
    return Out(summary=ctx["plan"], evidence=ev.items, recommendations=[ctx["plan"]], findings=["Changing nurse needs separate Head Nurse approval"])


def _mt_proposal(cur, ctx):
    return {"summary": ctx["plan"], "effects": ["Create the recovery session", "Open a missed-therapy follow-up case"], "fields": [
        {"name": "nurse_id", "label": "Nurse", "required": True, "default": ctx["nurses"][0]["nurse_id"], "options": [{"value": n["nurse_id"], "label": f"{n['nurse_name']} · {n['shift']}{' · current nurse' if n['is_current_assignment'] else ''}"} for n in ctx["nurses"]]},
        {"name": "hours", "label": "When", "required": True, "default": "24", "options": [{"value": h, "label": f"In {h} hours"} for h in ("4", "24", "48")]},
        {"name": "mode", "label": "How", "required": True, "default": ctx["mode"], "options": [{"value": m, "label": m} for m in ("Home visit", "In-person", "Remote")]}]}


def _mt_book(cur, ctx, actor):
    c = ctx["choice"]
    nurse = _pick(ctx, "nurses", "nurse_id", c.get("nurse_id"))
    if not nurse or c.get("hours") not in ("4", "24", "48") or c.get("mode") not in ("Home visit", "In-person", "Remote"):
        raise HTTPException(422, {"error": "Choose a nurse, time and delivery mode."})
    sid, iid = new_id("SES"), new_id("INT")
    cur.execute("INSERT INTO therapy_sessions VALUES (%s,%s,%s,NOW()+make_interval(hours=>%s),'Scheduled',%s,NULL)", (sid, ctx["episode_id"], ctx["patient_id"], int(c["hours"]), c["mode"]))
    cur.execute("INSERT INTO intervention_cases VALUES (%s,%s,%s,%s,'Missed therapy follow-up',%s,'Open',NOW(),NULL)", (iid, ctx["patient_id"], ctx["episode_id"], ctx["current_nurse"], "High" if ctx.get("priority") in ("critical", "high") else "Medium"))
    audit(cur, actor, "therapy_sessions", sid, "RECOVERY_SESSION_BOOKED", {"missed_session": ctx["session_id"]}, {"mode": c["mode"], "in_hours": c["hours"]})
    audit(cur, actor, "intervention_cases", iid, "INTERVENTION_OPENED", {}, {"patient_id": ctx["patient_id"]})
    ctx.update(new_session=sid, chosen_nurse=nurse, nurse_change=nurse["nurse_id"] != ctx["current_nurse"])
    h = scalar(cur, "SELECT hospital_id FROM patients WHERE patient_id=%s", (ctx["patient_id"],))
    notify(cur, "Nurse", "medium", "Recovery session booked", f"{ctx['patient_id']}: {c['mode'].lower()} in {c['hours']} hours.", hospital_id=h, nurse_id=ctx["current_nurse"], screen="my-shift", run_id=ctx["run_id"])
    ev = E()
    ev.add("New session", sid, "therapy_sessions", sid); ev.add("Follow-up case", iid, "intervention_cases", iid)
    return Out(summary=f"Recovery session {sid} booked.", evidence=ev.items)


def _mt_nurse_proposal(cur, ctx):
    return {"summary": f"Change the assigned nurse for {ctx['patient_id']} from {ctx['current_nurse']} to {ctx['chosen_nurse']['nurse_name']}.", "fields": [], "effects": ["End the current assignment", "Create the new assignment through H6", "Update both workloads"]}


def _mt_nurse_change(cur, ctx, actor):
    from app.routes.h6_agent import apply_approval
    r = apply_approval(cur, actor, ctx["patient_id"], ctx["chosen_nurse"]["nurse_id"], ctx["specialty"])
    ev = E()
    ev.add("New assignment", r["assignment_id"], "nurse_patient_assignment", r["assignment_id"])
    return Out(summary=f"{ctx['chosen_nurse']['nurse_name']} is now assigned.", evidence=ev.items)


# ------------------------------------------------------------------ equipment request
def _eq_elig(cur, ctx):
    p, ev = one(cur, "SELECT * FROM patients WHERE patient_id=%s", (ctx["patient_id"],)), E()
    ev.add("Care status", p["discharge_status"], "patients", p["patient_id"])
    if p["discharge_status"] == "Discharged":
        raise HTTPException(409, {"error": "Stopped by H4. The patient is discharged."})
    dup = one(cur, "SELECT d.device_id FROM device_patient_assignment a JOIN medical_devices d USING (device_id) WHERE a.patient_id=%s AND a.active_status AND d.device_type=%s", (p["patient_id"], ctx["device_type"]))
    if dup:
        raise HTTPException(409, {"error": f"Stopped by H4. The patient already has {dup['device_id']}; report a fault instead."})
    ev.add("Duplicate device", False, "device_patient_assignment")
    return Out(summary="Patient is in care and has no device of this type.", evidence=ev.items, missing=["A clinician order must be confirmed by the approver: orders are not in this dataset"])


def _eq_screen(cur, ctx):
    p, ev = one(cur, "SELECT p.*,h.city hcity,h.state hstate,h.hospital_name FROM patients p JOIN hospitals h USING (hospital_id) WHERE patient_id=%s", (ctx["patient_id"],)), E()
    target = {"hospital_id": p["hospital_id"], "device_type": ctx["device_type"], "device_id": "", "zone": f"{ctx['unit']}:bed", "city": p["hcity"], "state": p["hstate"]}
    r = replacement_options(cur, target)
    ctx.update(replacements=r["eligible"], hospital_id=p["hospital_id"])
    for x in r["eligible"][:5]:
        ev.add(f"Eligible {x['device_id']}", f"{x['zone']}, {x.get('metres', x.get('km'))} {'km' if x['remote'] else 'm'}", "medical_devices", x["device_id"])
    for x in r["excluded"][:6]:
        ev.add(f"Excluded {x['device_id']}", "; ".join(x["reasons"]), "medical_devices", x["device_id"])
    if not r["eligible"]:
        raise HTTPException(409, {"error": f"Stopped by M2. No eligible {ctx['device_type'].lower()} was found."})
    return Out(summary=f"{len(r['eligible'])} eligible, {len(r['excluded'])} excluded.", evidence=ev.items, findings=[f"{x['device_id']}: {'; '.join(x['reasons'])}" for x in r["excluded"][:5]])


def _eq_plan(cur, ctx):
    ev, b = E(), ctx["replacements"][0]
    ev.add("Recommended device", b["device_id"], "S3", b["device_id"]); ev.add("From", b["hospital"] if b["remote"] else b["zone"], "S3"); ev.add("Health score", b["health_score"], "medical_devices", b["device_id"])
    ctx["plan"] = f"Allocate {b['device_id']}, the nearest eligible {ctx['device_type'].lower()}."
    return Out(summary=ctx["plan"], evidence=ev.items, recommendations=[ctx["plan"]], findings=["Eligibility was checked before distance"])


def _eq_proposal(cur, ctx):
    return {"summary": ctx["plan"], "effects": ["Reserve the device", "Ask the nurse to confirm at the bedside"], "checklist": ["A clinician order for this device exists"], "fields": [
        {"name": "device_id", "label": "Device", "required": True, "default": ctx["replacements"][0]["device_id"], "options": [{"value": r["device_id"], "label": f"{r['device_id']} · {r['hospital'] if r['remote'] else r['zone']} · health {r['health_score']}"} for r in ctx["replacements"]]}]}


def _eq_reserve(cur, ctx, actor):
    ctx["chosen"] = _pick(ctx, "replacements", "device_id", ctx["choice"].get("device_id"))
    if not ctx["chosen"]:
        raise HTTPException(422, {"error": "Choose a device."})
    d = device(cur, ctx["chosen"]["device_id"])
    if not d["available"]:
        raise HTTPException(409, {"error": f"{d['device_id']} is no longer available: {d['blocks'][0]}."})
    place(cur, actor, d["device_id"], "PORTER")
    audit(cur, actor, "medical_devices", d["device_id"], "DEVICE_RESERVED", {"zone": d["zone"]}, {"zone": "PORTER", "patient_id": ctx["patient_id"]})
    ev = E()
    ev.add("Reserved", d["device_id"], "cc_device_placement", d["device_id"])
    return Out(summary=f"{d['device_id']} released to the porter hub.", evidence=ev.items)


def _eq_bedside(cur, ctx):
    return {"summary": f"Confirm {ctx['chosen']['device_id']} is at the bedside and working for {ctx['patient_id']}.", "fields": [], "effects": ["Link the device to the patient"], "checklist": ["Right patient", "Device passes self-test"]}


def _eq_link(cur, ctx, actor):
    aid = assign_to_patient(cur, actor, ctx["chosen"]["device_id"], ctx["patient_id"], "Equipment request", f"{ctx['unit']}:bed")
    ev = E()
    ev.add("Assignment", aid, "device_patient_assignment", aid)
    return Out(summary=f"{ctx['chosen']['device_id']} is linked to {ctx['patient_id']}.", evidence=ev.items)


def _h1(cur, ctx):
    if not ctx.get("patient_id"):
        return Out(summary="No patient is linked, so patient risk does not apply.", findings=["Not applicable"])
    if scalar(cur, "SELECT discharge_status FROM patients WHERE patient_id=%s", (ctx["patient_id"],)) == "Discharged":
        return Out(summary="The linked patient is discharged, so no risk review applies.", findings=["Close the stale device assignment"])
    out = AGENTS["H1"].fn(cur, {"patient_id": ctx["patient_id"]}, ag.SYSTEM)
    ctx["priority"] = out.data["priority"]
    return out


DEFINITIONS: dict[str, list] = {
    "DEVICE_FAILURE": [
        Step("C1", "Receive and route the failure", _route("DEVICE_FAILURE")), Step("M1", "Identify the device", _agent("M1", "device_id")), Step("M2", "Check condition and alarms", _agent("M2", "device_id")),
        Step("H3", "Find the affected patient and facility", _impact), Step("H1", "Review recorded patient risk", _h1), Step("M4", "Score failure risk", _agent("M4", "device_id")),
        Step("S3", "Find eligible replacements", _options), Step("M5", "Find service options", _service), Step("H5", "Prepare the recommendation", _device_plan, reason=True),
        Gate("biomed_device_plan", "Approve the repair and replacement plan", _plan_proposal), Action("Withdraw the device and open service", _failure_withdraw),
        Gate("nurse_bedside", "Confirm the replacement at the bedside", _bedside_proposal, _needs_bedside), Action("Swap the device assignment", _bedside_swap, _needs_bedside),
        Step("M6", "Start tracking the service commitment", _track), Step("C6", "Verify the audit record", _record)],
    "DEVICE_RECALL": [
        Step("C1", "Receive and route the recall", _route("DEVICE_RECALL")), Step("M3", "Match the recall to a device", _recall_match), Step("M1", "Identify the device", _agent("M1", "device_id")),
        Step("S1", "Check the record labels", _recall_data), Step("H3", "Find the affected patient and facility", _impact), Step("H1", "Review recorded patient risk", _h1),
        Step("S3", "Find eligible replacements", _options), Step("M5", "Find a technician", _service), Step("H5", "Prepare the recommendation", _device_plan, reason=True),
        Gate("biomed_recall_plan", "Approve the recall response", _plan_proposal), Action("Withdraw the device and record the recall", _recall_withdraw),
        Gate("nurse_bedside", "Confirm the replacement at the bedside", _bedside_proposal, _needs_bedside), Action("Swap the device and quarantine the old one", _bedside_swap, _needs_bedside),
        Step("M6", "Start tracking the service commitment", _track), Step("C6", "Verify the audit record", _record)],
    "WEATHER_DISRUPTION": [
        Step("C1", "Receive and route the disruption", _route("WEATHER_DISRUPTION")), Step("S4", "Retrieve and assess the weather", _wx_fetch), Step("S3", "Map the affected area", _wx_area),
        Step("S2", "Check shipments and alternative hubs", _wx_ships), Step("H2", "Check affected home visits", _wx_visits), Step("H5", "Prepare the response plan", _wx_plan, reason=True),
        Gate("logistics_reroute", "Approve the shipment plan", _wx_ship_proposal), Action("Reroute shipments and raise the alert", _wx_ship_action),
        Gate("coordinator_visits", "Approve the home-visit plan", _wx_visit_proposal, lambda c: bool(c["visits"])), Action("Update the affected visits", _wx_visit_action, lambda c: bool(c["visits"])),
        Step("C6", "Verify the audit record", _record)],
    "MISSED_THERAPY": [
        Step("C1", "Receive and route the missed session", _route("MISSED_THERAPY")), Step("H2", "Review adherence", _mt_detect), Step("H1", "Review recorded patient risk", _h1), Step("H4", "Check eligibility", _mt_elig),
        Step("H6", "Match nurses", _mt_match, reason=True), Step("S3", "Check location context", _mt_place), Step("H5", "Prepare the recovery plan", _mt_plan, reason=True),
        Gate("coordinator_therapy", "Approve the recovery plan", _mt_proposal), Action("Book the session and open a case", _mt_book),
        Gate("head_nurse_assignment", "Approve the change of nurse", _mt_nurse_proposal, lambda c: bool(c.get("nurse_change"))), Action("Change the assigned nurse through H6", _mt_nurse_change, lambda c: bool(c.get("nurse_change"))),
        Step("C6", "Verify the audit record", _record)],
    "EQUIPMENT_REQUEST": [
        Step("C1", "Receive and route the request", _route("EQUIPMENT_REQUEST")), Step("H4", "Check the patient and duplicates", _eq_elig), Step("M2", "Screen devices", _eq_screen),
        Step("H5", "Prepare the recommendation", _eq_plan, reason=True), Gate("equipment_allocation", "Approve the allocation", _eq_proposal), Action("Reserve and release the device", _eq_reserve),
        Gate("nurse_bedside", "Confirm at the bedside", _eq_bedside), Action("Link the device to the patient", _eq_link), Step("C6", "Verify the audit record", _record)],
}
NAMES = {"DEVICE_FAILURE": "Device failure", "DEVICE_RECALL": "Device recall", "WEATHER_DISRUPTION": "Weather disruption", "MISSED_THERAPY": "Missed therapy", "EQUIPMENT_REQUEST": "Equipment request"}


# ------------------------------------------------------------------ engine
def _connect():
    return get_db_pool().connection()


def _begin_step(run_id: str, seq: int, agent: str, title: str, kind: str, ctx: dict) -> int:
    with _connect() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute("INSERT INTO cc_agent_steps(run_id,seq,agent_id,title,kind,status,hospital_id,patient_id) VALUES (%s,%s,%s,%s,%s,'running',%s,%s) RETURNING step_id", (run_id, seq, agent, title, kind, ctx.get("hospital_id"), ctx.get("patient_id")))
        return cur.fetchone()["step_id"]


def _end_step(cur, step_id: int, status: str, out: Out | None, started: float, reasoning: dict | None = None, error: str | None = None) -> None:
    cur.execute("UPDATE cc_agent_steps SET status=%s,output=%s,reasoning=%s,error=%s,finished_at=clock_timestamp(),duration_ms=%s WHERE step_id=%s",
                (status, dumps(out.model_dump()) if out else None, dumps(reasoning) if reasoning else None, error, round((time.time() - started) * 1000), step_id))


def _save(cur, run_id: str, ctx: dict, position: int, status: str = "running", error: str | None = None, result: dict | None = None) -> None:
    cur.execute("UPDATE cc_workflow_runs SET context=%s,position=%s,status=%s,error=%s,result=COALESCE(%s,result),hospital_id=COALESCE(%s,hospital_id),patient_id=COALESCE(%s,patient_id),updated_at=NOW() WHERE run_id=%s",
                (dumps(ctx), position, status, error, dumps(result) if result else None, ctx.get("hospital_id"), ctx.get("patient_id"), run_id))


def _message(exc: Exception) -> str:
    if isinstance(exc, HTTPException):
        return exc.detail.get("error") if isinstance(exc.detail, dict) else str(exc.detail)
    if isinstance(exc, weather.WeatherUnavailable):
        return str(exc)
    return "This step failed unexpectedly. No change from it was saved."


def _fail(run_id: str, ctx: dict, position: int, step_id: int | None, started: float, exc: Exception) -> None:
    text = _message(exc)
    if not isinstance(exc, (HTTPException, weather.WeatherUnavailable)):
        log.exception("workflow %s failed at %s", run_id, position)
    with _connect() as conn, conn.cursor(row_factory=dict_row) as cur:
        if step_id:
            _end_step(cur, step_id, "failed", None, started, error=text)
        _save(cur, run_id, ctx, position, "failed", text)
        audit(cur, "Care Compass workflow engine", "workflow", run_id, "WORKFLOW_FAILED", {}, {"step": position, "reason": text})
        notify(cur, ctx["started_role"], "high", f"Workflow stopped: {ctx['title']}", text, hospital_id=ctx.get("hospital_id"), screen="workflows", run_id=run_id)


def advance(run_id: str, approver: dict | None = None) -> None:
    """Run steps until the next human gate, completion or failure."""
    with _connect() as conn, conn.cursor(row_factory=dict_row) as cur:
        run = one(cur, "SELECT * FROM cc_workflow_runs WHERE run_id=%s", (run_id,))
    if not run or run["status"] != "running":
        return
    ctx, definition, i = run["context"], DEFINITIONS[run["workflow"]], run["position"]
    while i < len(definition):
        item, step_id, started = definition[i], None, time.time()
        try:
            if isinstance(item, (Gate, Action)) and not item.when(ctx):
                i += 1
                continue
            if isinstance(item, Gate):
                with _connect() as conn, conn.cursor(row_factory=dict_row) as cur:
                    roles = load_policy()["approval_gates"][item.gate]
                    cur.execute("INSERT INTO cc_approvals(approval_id,run_id,gate,title,hospital_id,patient_id,proposal) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                                (new_id("APR"), run_id, item.gate, item.title, ctx.get("hospital_id"), ctx.get("patient_id"), dumps(item.build(cur, ctx))))
                    cur.execute("INSERT INTO cc_agent_steps(run_id,seq,agent_id,title,kind,status,hospital_id,patient_id) VALUES (%s,%s,'C5',%s,'human','awaiting_approval',%s,%s)", (run_id, i, item.title, ctx.get("hospital_id"), ctx.get("patient_id")))
                    _save(cur, run_id, ctx, i, "awaiting_approval")
                    for r in roles:
                        notify(cur, r, "high", f"Decision needed: {item.title}", ctx["title"], hospital_id=ctx.get("hospital_id"), nurse_id=ctx.get("nurse_id") if r == "Nurse" else None, screen="workflows", run_id=run_id)
                return
            step_id = _begin_step(run_id, i, item.agent if isinstance(item, Step) else "C2", item.title, "agent" if isinstance(item, Step) else "action", ctx)
            with _connect() as conn, conn.cursor(row_factory=dict_row) as cur:
                out = item.fn(cur, ctx) if isinstance(item, Step) else item.fn(cur, ctx, approver)
                if isinstance(item, Action):  # operational writes, audit and progress commit together
                    _end_step(cur, step_id, "completed", out, started)
                    _save(cur, run_id, ctx, i + 1)
            if isinstance(item, Step):
                reasoning = ai.reason(item.agent, AGENTS[item.agent].responsibility, out.model_dump(), brief=AGENTS[item.agent].brief, tier=AGENTS[item.agent].tier) if item.reason else None
                state = "degraded" if reasoning and reasoning["status"] != "available" else "completed"
                with _connect() as conn, conn.cursor(row_factory=dict_row) as cur:
                    _end_step(cur, step_id, state, out, started, reasoning)
                    _save(cur, run_id, ctx, i + 1)
            i += 1
        except Exception as exc:
            _fail(run_id, ctx, i, step_id, started, exc)
            return
    with _connect() as conn, conn.cursor(row_factory=dict_row) as cur:
        last = [r["output"]["summary"] for r in rows(cur, "SELECT output FROM cc_agent_steps WHERE run_id=%s AND kind='action' AND output IS NOT NULL ORDER BY seq", (run_id,))]
        _save(cur, run_id, ctx, i, "completed", result={"outcomes": last})
        audit(cur, "Care Compass workflow engine", "workflow", run_id, "WORKFLOW_COMPLETED", {}, {"workflow": run["workflow"], "outcomes": last})
        for r in {ctx["started_role"], "Healthcare Command Lead"}:
            notify(cur, r, "low", f"Completed: {ctx['title']}", " ".join(last) or "No change was needed.", hospital_id=ctx.get("hospital_id"), screen="workflows", run_id=run_id)


def submit(run_id: str, approver: dict | None = None) -> None:
    _pool.submit(advance, run_id, approver)


def recover_interrupted() -> int:
    """A restart cannot resume a half-finished step safely, so it is reported as interrupted."""
    with _connect() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute("UPDATE cc_workflow_runs SET status='failed',error='The service restarted while this step was running. Start the workflow again.',updated_at=NOW() WHERE status='running' RETURNING run_id")
        ids = [r["run_id"] for r in cur.fetchall()]
        cur.execute("UPDATE cc_agent_steps SET status='failed',error='Interrupted by a service restart',finished_at=NOW() WHERE status='running'")
    return len(ids)


def start(cur, actor: dict, workflow: str, body: dict) -> str:
    """Validate, scope-check and create a run. The caller submits it after commit."""
    if workflow not in DEFINITIONS:
        raise HTTPException(404, {"error": "Workflow not found."})
    if role_of(actor) not in load_policy()["workflow_start"][workflow]:
        raise HTTPException(403, {"error": "Your role is not authorised to start this workflow."})
    ctx: dict[str, Any] = {}
    if workflow == "DEVICE_FAILURE":
        d = device(cur, body.get("device_id") or "")
        assert_hospital(cur, actor, d["hospital_id"])
        if role_of(actor) == "Nurse" and not d["assigned_patient_id"]:
            raise HTTPException(403, {"error": "Nurses can report devices that are with their own patients."})
        if role_of(actor) == "Nurse":
            assert_patient(cur, actor, d["assigned_patient_id"])
        if d["open_ticket_id"]:
            raise HTTPException(409, {"error": f"{d['device_id']} already has open ticket {d['open_ticket_id']}."})
        ctx = {"device_id": d["device_id"], "failure_type": body["failure_type"], "severity": body["severity"], "description": body.get("description", ""), "hospital_id": d["hospital_id"]}
        subject, title = ("device", d["device_id"]), f"{d['device_type']} {d['device_id']}: {body['failure_type'].lower()}"
    elif workflow == "DEVICE_RECALL":
        r = one(cur, "SELECT r.*,d.hospital_id,d.device_type FROM recall_cases r JOIN medical_devices d USING (device_id) WHERE recall_case_id=%s", (body.get("recall_case_id"),))
        if not r or r["status"] == "Closed":
            raise HTTPException(409, {"error": "This recall is not open."})
        assert_hospital(cur, actor, r["hospital_id"])
        tk = scalar(cur, "SELECT ticket_id FROM service_tickets WHERE device_id=%s AND LOWER(status) NOT IN ('closed','verified','resolved')", (r["device_id"],))
        if tk:
            raise HTTPException(409, {"error": f"{r['device_id']} already has open ticket {tk}."})
        ctx = {"recall_case_id": r["recall_case_id"], "hospital_id": r["hospital_id"], "description": "Recall response"}
        subject, title = ("recall", r["recall_case_id"]), f"Recall {r['recall_case_id']}: {r['device_type']} {r['device_id']}"
    elif workflow == "WEATHER_DISRUPTION":
        hid = body.get("hospital_id") or scope_hospital(cur, actor) or "HOSP0034"
        assert_hospital(cur, actor, hid)
        h = one(cur, "SELECT * FROM hospitals WHERE hospital_id=%s", (hid,))
        if not h:
            raise HTTPException(404, {"error": "Hospital not found."})
        ctx = {"hospital_id": hid, "preset": body.get("preset")}
        subject, title = ("hospital", hid), f"Weather disruption: {h['city']}"
    elif workflow == "MISSED_THERAPY":
        s = one(cur, "SELECT * FROM therapy_sessions WHERE session_id=%s", (body.get("session_id"),))
        if not s:
            raise HTTPException(404, {"error": "Session not found."})
        p = assert_patient(cur, actor, s["patient_id"])
        if s["session_status"] != "Missed":
            raise HTTPException(409, {"error": "This session is not marked as missed."})
        if scalar(cur, "SELECT count(*) FROM cc_workflow_runs WHERE workflow='MISSED_THERAPY' AND subject_id=%s AND status='completed'", (s["session_id"],)):
            raise HTTPException(409, {"error": "This session has already been recovered."})
        ctx = {"session_id": s["session_id"], "patient_id": s["patient_id"], "hospital_id": p["hospital_id"]}
        subject, title = ("session", s["session_id"]), f"Missed therapy: {s['patient_id']}"
    else:
        p = assert_patient(cur, actor, body.get("patient_id") or "")
        ctx = {"patient_id": p["patient_id"], "device_type": body["device_type"], "unit": body["unit"], "hospital_id": p["hospital_id"], "nurse_id": p["assigned_nurse_id"]}
        subject, title = ("patient", f"{p['patient_id']}:{body['device_type']}"), f"{body['device_type']} for {p['patient_id']}"
    run_id = new_id("RUN")
    ctx.update(run_id=run_id, workflow=workflow, title=title, started_role=role_of(actor), started_at=utcnow().isoformat())
    try:
        cur.execute("INSERT INTO cc_workflow_runs(run_id,workflow,title,status,subject_type,subject_id,hospital_id,patient_id,input,context,started_by,started_role) VALUES (%s,%s,%s,'running',%s,%s,%s,%s,%s,%s,%s,%s)",
                    (run_id, workflow, title, *subject, ctx.get("hospital_id"), ctx.get("patient_id"), dumps(body), dumps(ctx), actor_label(actor), role_of(actor)))
    except psycopg.errors.UniqueViolation:
        raise HTTPException(409, {"error": "This workflow is already running for the same subject."}) from None
    audit(cur, actor, "workflow", run_id, "WORKFLOW_STARTED", {}, {"workflow": workflow, "subject": subject[1]})
    return run_id


def decide(cur, actor: dict, approval_id: str, approve: bool, choice: dict, note: str, confirmed: bool = False) -> str:
    """Record one human decision. The row lock makes a double click or a second approver fail cleanly."""
    a = one(cur, "SELECT * FROM cc_approvals WHERE approval_id=%s FOR UPDATE", (approval_id,))
    if not a:
        raise HTTPException(404, {"error": "Decision not found."})
    if role_of(actor) not in load_policy()["approval_gates"].get(a["gate"], []):
        raise HTTPException(403, {"error": "Your role is not authorised to make this decision."})
    if a["hospital_id"] and role_of(actor) != "Nurse":
        assert_hospital(cur, actor, a["hospital_id"])
    if role_of(actor) == "Nurse":
        assert_patient(cur, actor, a["patient_id"] or "")
    if a["status"] != "pending":
        raise HTTPException(409, {"error": f"This decision was already {a['status']} by {a['decided_by']}."})
    if not approve and len(note) < 3:
        raise HTTPException(422, {"error": "Give a short reason for rejecting."})
    if approve:
        if a["proposal"].get("checklist") and not confirmed:
            raise HTTPException(422, {"error": "Confirm every checklist item before approving."})
        for f in a["proposal"].get("fields", []):
            v = choice.get(f["name"], "")
            if v not in [o["value"] for o in f["options"]] or (f.get("required") and not v):
                raise HTTPException(422, {"error": f"Choose a valid option for {f['label'].lower()}."})
    cur.execute("UPDATE cc_approvals SET status=%s,choice=%s,note=%s,decided_by=%s,decided_role=%s,decided_at=NOW() WHERE approval_id=%s",
                ("approved" if approve else "rejected", dumps(choice), note or None, actor_label(actor), role_of(actor), approval_id))
    run = one(cur, "SELECT * FROM cc_workflow_runs WHERE run_id=%s FOR UPDATE", (a["run_id"],))
    ctx = {**run["context"], "choice": choice}
    cur.execute("UPDATE cc_agent_steps SET status=%s,finished_at=NOW(),duration_ms=(EXTRACT(EPOCH FROM NOW()-started_at)*1000)::int,output=%s WHERE run_id=%s AND seq=%s AND kind='human'",
                ("completed" if approve else "rejected", dumps({"summary": f"{'Approved' if approve else 'Rejected'} by {actor_label(actor)}.", "findings": [note] if note else []}), a["run_id"], run["position"]))
    _save(cur, a["run_id"], ctx, run["position"] + 1, "running" if approve else "rejected", None if approve else f"Rejected: {note}")
    audit(cur, actor, "approval", approval_id, "DECISION_APPROVED" if approve else "DECISION_REJECTED", {"gate": a["gate"]}, {"run_id": a["run_id"], "choice": choice, "note": note, "checklist": a["proposal"].get("checklist", []) if approve else []})
    if not approve:
        notify(cur, run["started_role"], "medium", f"Rejected: {run['title']}", note, hospital_id=run["hospital_id"], screen="workflows", run_id=run["run_id"])
    return a["run_id"]


def run_filter(cur, actor: dict) -> tuple[str, list]:
    if role_of(actor) == "Nurse":
        # A run has no patient until the impact step has read it, so its starter keeps access to it until then.
        return "(w.patient_id IN (SELECT patient_id FROM nurse_patient_assignment WHERE nurse_id=%s AND active_status) OR (w.patient_id IS NULL AND w.started_by=%s))", [actor["nurseId"], actor_label(actor)]
    h = scope_hospital(cur, actor)
    return ("w.hospital_id=%s", [h]) if h else ("TRUE", [])


def visible_run(cur, actor: dict, run_id: str) -> dict:
    where, params = run_filter(cur, actor)
    r = one(cur, f"SELECT w.* FROM cc_workflow_runs w WHERE w.run_id=%s AND {where}", [run_id, *params])
    if not r:
        raise HTTPException(404, {"error": "Workflow not found in your scope."})
    return r


def detail(cur, actor: dict, run_id: str) -> dict:
    run = visible_run(cur, actor, run_id)
    steps = {s["seq"]: s for s in rows(cur, "SELECT step_id,seq,agent_id,title,kind,status,output,reasoning,error,started_at,finished_at,duration_ms FROM cc_agent_steps WHERE run_id=%s ORDER BY step_id", (run_id,))}
    timeline = []
    for i, item in enumerate(DEFINITIONS[run["workflow"]]):
        if i in steps:
            timeline.append(steps[i])
        elif run["status"] in ("running", "awaiting_approval") or (i >= run["position"] and run["status"] != "completed"):
            timeline.append({"seq": i, "agent_id": item.agent if isinstance(item, Step) else "C5" if isinstance(item, Gate) else "C2", "title": item.title,
                             "kind": "agent" if isinstance(item, Step) else "human" if isinstance(item, Gate) else "action", "status": "pending" if run["status"] in ("running", "awaiting_approval") else "not_run"})
    gates = load_policy()["approval_gates"]
    approvals = rows(cur, "SELECT * FROM cc_approvals WHERE run_id=%s ORDER BY requested_at", (run_id,))
    for a in approvals:
        a["roles"] = gates[a["gate"]]
        a["can_decide"] = a["status"] == "pending" and role_of(actor) in a["roles"]
    return {**{k: run[k] for k in ("run_id", "workflow", "title", "status", "subject_type", "subject_id", "hospital_id", "patient_id", "started_by", "started_role", "created_at", "updated_at", "error", "result")},
            "name": NAMES[run["workflow"]], "timeline": timeline, "approvals": approvals, "weather": run["context"].get("wx"),
            "audit": rows(cur, """SELECT action,entity_type,entity_id,performed_by,event_datetime_utc FROM audit_log WHERE entity_id=%s OR entity_id IN (SELECT approval_id FROM cc_approvals WHERE run_id=%s)
              OR entity_id IN (SELECT e->>'record_id' FROM cc_agent_steps s,jsonb_array_elements(s.output->'evidence') e WHERE s.run_id=%s AND s.kind='action') ORDER BY event_datetime_utc""", (run_id, run_id, run_id))}
