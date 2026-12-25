"""Shared helpers: scope, audit, geography and campus model for the command platform."""
from __future__ import annotations

import json
import math
import secrets
import time
from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException

from app.permissions import actor_label, load_policy

DEMO = "DEMO"          # scenario_id on every synthetic record added by the demo window
AUDIT_SCOPE = "CMD"    # scenario_id on audit rows written by this package
DEVICE_CLOSED = ("closed", "verified", "resolved")
NON_CLOSED_TICKET = "LOWER(t.status) NOT IN ('closed','verified','resolved')"
OPEN_SHIPMENT = "LOWER(s.shipment_status) NOT IN ('delivered','cancelled','canceled')"


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_id(prefix: str) -> str:
    return f"{prefix}-{int(time.time() * 1000)}-{secrets.token_hex(2).upper()}"


def rows(cur, sql: str, params: Any = ()) -> list[dict]:
    cur.execute(sql, params or None)
    return cur.fetchall()


def one(cur, sql: str, params: Any = ()) -> dict | None:
    cur.execute(sql, params or None)
    return cur.fetchone()


def scalar(cur, sql: str, params: Any = ()) -> Any:
    row = one(cur, sql, params)
    return next(iter(row.values())) if row else None


def audit(cur, actor: dict | str, entity_type: str, entity_id: Any, action: str, before: Any = None, after: Any = None) -> None:
    who = actor if isinstance(actor, str) else f"{actor_label(actor)} · {actor.get('role')}"
    cur.execute(
        """INSERT INTO public.audit_log
           (audit_id,event_datetime_utc,entity_type,entity_id,action,previous_value,new_value,performed_by,scenario_id)
           VALUES (%s,NOW(),%s,%s,%s,%s,%s,%s,%s)""",
        (f"AUD-{int(time.time() * 1000)}-{secrets.token_hex(4)}", entity_type, str(entity_id)[:64], action,
         json.dumps(before if before is not None else {}, default=str),
         json.dumps(after if after is not None else {}, default=str), who, AUDIT_SCOPE))


def notify(cur, role: str, severity: str, title: str, body: str, *, hospital_id=None, nurse_id=None,
           screen=None, run_id=None, dedupe=None) -> None:
    cur.execute(
        """INSERT INTO cc_notifications(role,hospital_id,nurse_id,severity,title,body,screen,run_id,dedupe_key)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (dedupe_key) DO NOTHING""",
        (role, hospital_id, nurse_id, severity, title, body, screen, run_id, dedupe))


# ---------- access ----------
def role_of(actor: dict) -> str:
    return str(actor.get("role") or "")


def policy_roles(section: str, key: str) -> list[str]:
    return load_policy().get(section, {}).get(key, [])


def require_action(actor: dict, action: str) -> None:
    if role_of(actor) not in policy_roles("actions", action):
        raise HTTPException(403, {"error": "Your role is not authorised for this action."})


def require_screen(actor: dict, *screens: str) -> None:
    allowed = load_policy().get("screens", {}).get(role_of(actor), [])
    if not any(s in allowed for s in screens):
        raise HTTPException(403, {"error": "Your role does not have access to this workspace."})


def sees_names(actor: dict) -> bool:
    return role_of(actor) in load_policy()["capabilities"]["see_patient_names"]


HOME_HOSPITAL = "HOSP0034"


def scope_hospital(cur, actor: dict) -> str | None:
    """The one hospital this persona is limited to, or None for network-wide personas."""
    role = role_of(actor)
    if role == "Nurse":
        hospital = scalar(cur, "SELECT hospital_id FROM nurses WHERE nurse_id=%s", (actor.get("nurseId"),))
        if not hospital:
            raise HTTPException(403, {"error": "This nurse account is not linked to a workforce record."})
        return hospital
    scope = load_policy().get("personas", {}).get(role, {}).get("scope")
    if scope == "hospital":
        return actor.get("hospitalId") or HOME_HOSPITAL
    if scope in ("network", "nursing"):
        # "nursing": the Head Nurse oversees every nurse and every patient under them, with names visible.
        return None
    raise HTTPException(403, {"error": "Your role does not have access to the command platform."})


def patient_filter(cur, actor: dict, alias: str = "p") -> tuple[str, list]:
    """SQL predicate limiting patient rows to what this actor may see."""
    hospital = scope_hospital(cur, actor)
    if role_of(actor) == "Nurse":
        return (f"EXISTS (SELECT 1 FROM nurse_patient_assignment xa WHERE xa.patient_id={alias}.patient_id "
                f"AND xa.nurse_id=%s AND xa.active_status)", [actor["nurseId"]])
    if hospital:
        return f"{alias}.hospital_id=%s", [hospital]
    return "TRUE", []


def assert_patient(cur, actor: dict, patient_id: str) -> dict:
    where, params = patient_filter(cur, actor)
    row = one(cur, f"SELECT p.* FROM patients p WHERE p.patient_id=%s AND {where}", [patient_id, *params])
    if not row:  # same answer for unknown and out-of-scope, so ids cannot be probed
        raise HTTPException(404, {"error": "Patient not found in your scope."})
    return row


def assert_nurse(cur, actor: dict, nurse_id: str) -> dict:
    """A nurse record the actor may oversee: a clinical nurse only themselves, others the nurses in their scope."""
    if role_of(actor) == "Nurse" and nurse_id != actor.get("nurseId"):
        raise HTTPException(404, {"error": "Nurse not found in your scope."})
    hospital = scope_hospital(cur, actor)
    row = one(cur, "SELECT n.*,h.hospital_name FROM nurses n JOIN hospitals h USING (hospital_id) WHERE n.nurse_id=%s AND (%s::text IS NULL OR n.hospital_id=%s)",
              (nurse_id, hospital, hospital))
    if not row:
        raise HTTPException(404, {"error": "Nurse not found in your scope."})
    return row


def caseload_filter(nurse_id: str, alias: str = "p") -> tuple[str, list]:
    """SQL predicate for the patients actively assigned to one nurse."""
    return (f"EXISTS (SELECT 1 FROM nurse_patient_assignment xa WHERE xa.patient_id={alias}.patient_id AND xa.nurse_id=%s AND xa.active_status)", [nurse_id])


def assert_hospital(cur, actor: dict, hospital_id: str | None) -> None:
    scope = scope_hospital(cur, actor)
    if scope and hospital_id != scope:
        raise HTTPException(404, {"error": "Record not found in your scope."})


def person(actor: dict, row: dict) -> str:
    """Patient label: names only for direct-care personas, the record id for everyone else."""
    if sees_names(actor) and row.get("first_name"):
        return f"{row['first_name']} {row['last_name']}"
    return row["patient_id"]


# ---------- geography ----------
# City-centre coordinates (public geography). The workbook's hospital coordinates are random and do not
# match the recorded cities, and technician coordinates are placeholders between 0 and 1, so neither is mapped.
CITY = {
    "Atlanta, GA": (33.749, -84.388), "Austin, TX": (30.267, -97.743), "Baltimore, MD": (39.290, -76.612),
    "Boston, MA": (42.360, -71.059), "Brooklyn, NY": (40.678, -73.944), "Buffalo, NY": (42.886, -78.878),
    "Burlington, VT": (44.476, -73.212), "Charlotte, NC": (35.227, -80.843), "Chicago, IL": (41.878, -87.630),
    "Cleveland, OH": (41.499, -81.694), "Colorado Springs, CO": (38.834, -104.821), "Columbus, OH": (39.961, -82.999),
    "Dallas, TX": (32.777, -96.797), "Denver, CO": (39.739, -104.990), "Detroit, MI": (42.331, -83.046),
    "Grand Rapids, MI": (42.963, -85.668), "Houston, TX": (29.760, -95.370), "Indianapolis, IN": (39.768, -86.158),
    "Kansas City, MO": (39.100, -94.579), "Las Vegas, NV": (36.170, -115.140), "Milwaukee, WI": (43.039, -87.907),
    "Nashville, TN": (36.163, -86.782), "New Orleans, LA": (29.951, -90.072), "New York, NY": (40.713, -74.006),
    "Omaha, NE": (41.257, -95.935), "Orlando, FL": (28.538, -81.379), "Philadelphia, PA": (39.953, -75.165),
    "Phoenix, AZ": (33.448, -112.074), "Pittsburgh, PA": (40.441, -79.996), "Raleigh, NC": (35.780, -78.639),
    "Salt Lake City, UT": (40.761, -111.891), "San Antonio, TX": (29.424, -98.494), "San Diego, CA": (32.716, -117.161),
    "San Francisco, CA": (37.775, -122.419), "Savannah, GA": (32.081, -81.091), "Seattle, WA": (47.606, -122.332),
    "Spokane, WA": (47.659, -117.426), "Springfield, IL": (39.782, -89.650), "St. Paul, MN": (44.954, -93.090),
    "Tampa, FL": (27.951, -82.457), "Tucson, AZ": (32.222, -110.975), "Washington, DC": (38.907, -77.037),
    "Worcester, MA": (42.263, -71.802),
}
REGION_HUB = {"Northeast": "DC001", "Southeast": "DC002", "Midwest": "DC003", "South Central": "DC004",
              "Mountain": "DC005", "Pacific": "DC006", "Northwest": "DC007", "Mid-Atlantic": "DC008"}
ZONES = {"North": (0.09, 0.0), "East": (0.0, 0.11), "South": (-0.09, 0.0), "West": (0.0, -0.11), "Central": (0.0, 0.0)}


def city_point(city: str, state: str) -> tuple[float, float] | None:
    return CITY.get(f"{city}, {state}")


def home_zone(patient_id: str) -> str:
    """Stable synthetic home zone: the dataset has a home city but no street address."""
    return list(ZONES)[sum(map(ord, patient_id)) % len(ZONES)]


def zone_point(city: str, state: str, zone: str) -> tuple[float, float] | None:
    base = city_point(city, state)
    if not base:
        return None
    dy, dx = ZONES[zone]
    return base[0] + dy, base[1] + dx


def km_between(a: tuple[float, float], b: tuple[float, float]) -> float:
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))


def road_estimate(a, b, kmh: float = 80) -> dict:
    """Estimate only: straight line x 1.25 at a fixed speed. Not a routed distance."""
    km = km_between(a, b) * 1.25
    return {"km": round(km, 1), "eta_min": round(km / kmh * 60), "basis": "estimate: straight line x 1.25"}


def routes(pairs: list) -> dict:
    """Road distance for many (origin, destination) pairs in one provider request; falls back to estimates."""
    from app.command import routing
    return routing.drive_many(pairs)


# ---------- campus ----------
UNIT_FLOOR = {"ICU": 4, "Cardiology": 3, "Med-Surg": 3, "OR": 2, "Radiology": 2, "ED": 1}
SUPPORT_ZONES = {"WORKSHOP": "Biomedical workshop", "PORTER": "Porter hub", "QUARANTINE": "Quarantine cage"}


def zone_label(zone: str) -> str:
    if zone in SUPPORT_ZONES:
        return SUPPORT_ZONES[zone]
    unit, _, place = zone.partition(":")
    return f"{unit} {'store' if place == 'store' else 'bedside'}"


def zone_floor(zone: str) -> int:
    return 1 if zone in SUPPORT_ZONES else UNIT_FLOOR.get(zone.partition(":")[0], 1)


def campus_metres(a: str, b: str) -> int:
    floors = abs(zone_floor(a) - zone_floor(b))
    return 0 if a == b else 20 + floors * 32 + (0 if a.partition(":")[0] == b.partition(":")[0] else 25)


DEVICE_SQL = """
SELECT d.*, h.hospital_name, h.city, h.state, pa.patient_id AS assigned_patient_id, pa.device_assignment_id,
  pl.zone AS placed_zone, rc.recall_case_id, rc.severity AS recall_severity,
  tk.ticket_id AS open_ticket_id, tk.status AS open_ticket_status,
  (SELECT count(*) FROM device_alarms a WHERE a.device_id=d.device_id
     AND LOWER(a.status) NOT IN ('resolved','closed','cleared')) AS open_alarms
FROM medical_devices d JOIN hospitals h USING (hospital_id)
LEFT JOIN LATERAL (SELECT patient_id, device_assignment_id FROM device_patient_assignment x
  WHERE x.device_id=d.device_id AND x.active_status ORDER BY assigned_datetime_utc DESC LIMIT 1) pa ON TRUE
LEFT JOIN cc_device_placement pl ON pl.device_id=d.device_id
LEFT JOIN LATERAL (SELECT recall_case_id, severity FROM recall_cases r WHERE r.device_id=d.device_id
  AND LOWER(r.status)<>'closed' LIMIT 1) rc ON TRUE
LEFT JOIN LATERAL (SELECT ticket_id, status FROM service_tickets t WHERE t.device_id=d.device_id
  AND LOWER(t.status) NOT IN ('closed','verified','resolved') ORDER BY ticket_created_utc DESC LIMIT 1) tk ON TRUE
"""


def enrich_device(d: dict) -> dict:
    """Add campus zone and the reasons, if any, that a device may not be allocated."""
    status = (d.get("operational_status") or "").lower()
    if d.get("placed_zone"):
        zone = d["placed_zone"]
    elif "maintenance" in status:
        zone = "WORKSHOP"
    else:
        zone = f"{d['location_unit']}:{'bed' if d.get('assigned_patient_id') else 'store'}"
    blocks = []
    if status != "operational":
        blocks.append(f"status is {d.get('operational_status')}")
    if d.get("recall_case_id"):
        blocks.append(f"open recall {d['recall_case_id']}")
    if d.get("open_ticket_id"):
        blocks.append(f"open service ticket {d['open_ticket_id']}")
    if d.get("next_maintenance_due") and d["next_maintenance_due"] < utcnow().date():
        blocks.append(f"maintenance overdue since {d['next_maintenance_due']}")
    if float(d.get("health_score") or 0) < 60:
        blocks.append(f"health score {d['health_score']} is below 60")
    if (d.get("battery_percent") or 0) < 20:
        blocks.append(f"battery {d['battery_percent']}% is below 20%")
    ready = not blocks
    if d.get("assigned_patient_id"):
        blocks.insert(0, "in use by a patient")
    d.update(zone=zone, zone_label=zone_label(zone), floor=zone_floor(zone), ready=ready, blocks=blocks,
             available=not blocks, use_state="In use" if d.get("assigned_patient_id") and ready else
             "Available" if not blocks else "Not ready")
    return d


def devices(cur, where: str = "TRUE", params: Any = ()) -> list[dict]:
    return [enrich_device(d) for d in rows(cur, f"{DEVICE_SQL} WHERE {where} ORDER BY d.device_id", params)]


def device(cur, device_id: str) -> dict:
    found = devices(cur, "d.device_id=%s", (device_id,))
    if not found:
        raise HTTPException(404, {"error": "Device not found."})
    return found[0]


def replacement_options(cur, target: dict, *, remote_limit: int = 3) -> dict:
    """Deterministic gate first (compatibility, readiness), distance only among eligible devices."""
    local = devices(cur, "d.hospital_id=%s AND d.device_type=%s AND d.device_id<>%s",
                    (target["hospital_id"], target["device_type"], target["device_id"]))
    eligible, excluded = [], []
    for d in local:
        item = {"device_id": d["device_id"], "model": f"{d['manufacturer']} {d['model']}", "hospital_id": d["hospital_id"],
                "hospital": d["hospital_name"], "zone": d["zone_label"], "health_score": float(d["health_score"]),
                "metres": campus_metres(d["zone"], target["zone"]), "remote": False}
        (eligible if d["available"] else excluded).append({**item, "reasons": d["blocks"]} if d["blocks"] else item)
    eligible.sort(key=lambda x: (x["metres"], -x["health_score"], x["device_id"]))
    if not eligible and remote_limit:
        origin = city_point(target["city"], target["state"])
        found = []
        for d in devices(cur, "d.hospital_id<>%s AND d.device_type=%s AND LOWER(d.operational_status)='operational'",
                         (target["hospital_id"], target["device_type"])):
            point = city_point(d["city"], d["state"])
            if d["available"] and point and origin:
                found.append(({"device_id": d["device_id"], "model": f"{d['manufacturer']} {d['model']}",
                               "hospital_id": d["hospital_id"], "hospital": d["hospital_name"], "zone": d["zone_label"],
                               "health_score": float(d["health_score"]), "remote": True}, point))
        # Shortlist by straight line, then route only the shortlist, so one provider request covers it.
        found.sort(key=lambda x: (km_between(x[1], origin), x[0]["device_id"]))
        short = found[:remote_limit * 3]
        trips = routes([(pt, origin) for _, pt in short]) if short else {}
        eligible = sorted(({**item, **trips[(pt, origin)]} for item, pt in short), key=lambda x: (x["km"], x["device_id"]))[:remote_limit]
    return {"eligible": eligible, "excluded": excluded}


SPECIALISM = {"Infusion Pump": "Infusion Systems", "Patient Monitor": "Patient Monitoring", "CT Scanner": "Imaging Systems",
              "MRI Scanner": "Imaging Systems", "Portable X-Ray": "Imaging Systems", "Ultrasound": "Imaging Systems",
              "Defibrillator": "Electrical Safety"}


def technician_options(cur, d: dict, limit: int = 5) -> list[dict]:
    want = SPECIALISM.get(d["device_type"], "Biomedical Engineering")
    hubs = {x["distribution_center_id"]: (float(x["latitude"]), float(x["longitude"]))
            for x in rows(cur, "SELECT distribution_center_id,latitude,longitude FROM distribution_centers")}
    here = city_point(d["city"], d["state"])
    trips = routes([(hub, here) for hub in hubs.values()]) if here else {}
    out = []
    for t in rows(cur, "SELECT * FROM technician_master"):
        exact = t["specialization"] == want
        if t["availability"] == "Busy" or not (exact or t["specialization"] == "Biomedical Engineering"):
            continue
        hub = hubs.get(REGION_HUB.get(t["region"], ""))
        trip = trips.get((hub, here)) if hub and here else None
        trip = trip or {"km": None, "eta_min": None, "basis": "no base location"}
        out.append({"technician_id": t["technician_id"], "name": t["technician_name"], "specialization": t["specialization"],
                    "exact_match": exact, "availability": t["availability"], "workload": t["current_workload"],
                    "region": t["region"], "certification": t["certification"], **trip})
    out.sort(key=lambda t: (t["availability"] != "Available", not t["exact_match"], t["km"] or 9e9, t["workload"], t["technician_id"]))
    return out[:limit]


SLA_LIVE_DAYS = 14


def sla(t: dict) -> dict:
    """SLA position. Workbook tickets older than two weeks are reported as backlog, not as live breaches."""
    created = t["ticket_created_utc"]
    due = created.timestamp() + int(t["sla_hours"]) * 3600
    left = round((due - time.time()) / 60)
    if (t.get("status") or "").lower() in DEVICE_CLOSED:
        state = "closed"
    elif time.time() - created.timestamp() > SLA_LIVE_DAYS * 86400:
        state = "backlog"
    else:
        state = "breached" if left < 0 else "at_risk" if left < 120 else "on_track"
    return {"sla_state": state, "minutes_left": left, "due_at": datetime.fromtimestamp(due, timezone.utc)}
