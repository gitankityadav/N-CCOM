"""Gap radars: deterministic detection of probable CARE and DEVICE gaps from live records."""
from __future__ import annotations

from app.command.core import NON_CLOSED_TICKET, OPEN_SHIPMENT, devices, rows, scalar, sla

SEV = {"Critical": 0, "High": 1, "Medium": 2, "Low": 3}


def _gap(code, domain, axis, severity, title, items, agents, owner, screen, start=None):
    """One gap. `items` is the live evidence; an empty list means the gap is resolved."""
    return {"code": code, "domain": domain, "axis": axis, "severity": severity if items else "Resolved", "title": title, "count": len(items),
            "evidence": items[:12], "agents": agents.split(), "owner": owner, "screen": screen, "start": start if items else None, "locked": severity in ("Critical", "High")}


def care(cur, h: str | None) -> list[dict]:
    H = (h, h)
    missed = rows(cur, """SELECT s.session_id id,s.patient_id||' · '||s.delivery_mode||' · '||to_char(s.scheduled_datetime_utc,'DD Mon HH24:MI') label FROM therapy_sessions s JOIN patients p USING (patient_id) JOIN therapy_episodes e USING (therapy_episode_id)
        WHERE s.session_status='Missed' AND s.scheduled_datetime_utc>NOW()-INTERVAL '7 days' AND p.discharge_status<>'Discharged' AND e.status='Active' AND (%s::text IS NULL OR p.hospital_id=%s)
        AND NOT EXISTS (SELECT 1 FROM cc_workflow_runs w WHERE w.subject_id=s.session_id AND w.status IN ('completed','running','awaiting_approval')) ORDER BY s.scheduled_datetime_utc DESC LIMIT 40""", H)
    ds = devices(cur, "pa.patient_id IS NOT NULL AND (%s::text IS NULL OR d.hospital_id=%s)", H)
    faulty = [{"id": d["device_id"], "label": f"{d['device_type']} {d['device_id']} with {d['assigned_patient_id']}: {', '.join(b for b in d['blocks'] if b != 'in use by a patient')}"} for d in ds if not d["ready"]]
    recalled = [{"id": d["recall_case_id"], "label": f"{d['device_type']} {d['device_id']} with {d['assigned_patient_id']} · {d['recall_case_id']}"} for d in ds if d["recall_case_id"]]
    stale = rows(cur, "SELECT a.device_id id,a.device_id||' still linked to discharged '||a.patient_id label FROM device_patient_assignment a JOIN patients p USING (patient_id) WHERE a.active_status AND p.discharge_status='Discharged' AND (%s::text IS NULL OR p.hospital_id=%s) ORDER BY 1 LIMIT 40", H)
    load = rows(cur, "SELECT nurse_id id,full_name||' · '||current_patient_load||' of '||patient_assignment_capacity label FROM nurses WHERE employment_status='Active' AND current_patient_load>=patient_assignment_capacity AND (%s::text IS NULL OR hospital_id=%s) ORDER BY 1 LIMIT 40", H)
    leave = rows(cur, "SELECT p.patient_id id,p.patient_id||' · nurse '||n.nurse_id||' is '||lower(n.employment_status) label FROM patients p JOIN nurses n ON n.nurse_id=p.assigned_nurse_id WHERE n.employment_status<>'Active' AND p.discharge_status<>'Discharged' AND (%s::text IS NULL OR p.hospital_id=%s) ORDER BY 1 LIMIT 40", H)
    late = rows(cur, "SELECT a.approval_id id,a.title||' · waiting '||(EXTRACT(EPOCH FROM NOW()-a.requested_at)/60)::int||' min' label FROM cc_approvals a WHERE a.status='pending' AND a.requested_at<NOW()-INTERVAL '30 minutes' AND a.gate IN ('nurse_bedside','coordinator_visits','coordinator_therapy','head_nurse_assignment','equipment_allocation') AND (%s::text IS NULL OR a.hospital_id=%s) ORDER BY a.requested_at LIMIT 40", H)
    risk = rows(cur, "SELECT r.risk_id id,r.patient_id||' · '||r.risk_type||' · '||r.severity label FROM risk_register r WHERE r.status='Open' AND r.severity IN ('Critical','High') AND (%s::text IS NULL OR r.hospital_id=%s) ORDER BY r.identified_datetime_utc DESC LIMIT 40", H)
    supply = rows(cur, "SELECT s.supply_plan_id id,s.patient_id||' · '||s.item_name||' · '||s.days_remaining||' days left' label FROM patient_supply_plan s JOIN patients p USING (patient_id) WHERE s.stockout_risk IN ('High','Critical') AND p.discharge_status<>'Discharged' AND (%s::text IS NULL OR p.hospital_id=%s) ORDER BY s.days_remaining LIMIT 40", H)
    return [
        _gap("care_recall_bedside", "CARE", "Safety", "Critical", "Recalled device still with a patient", recalled, "M3 S3 M5 H5 C5", "Biomedical Engineer Manager", "missions", {"workflow": "DEVICE_RECALL", "field": "recall_case_id"}),
        _gap("care_device_not_ready", "CARE", "Equipment", "High", "Patient device is not ready for use", faulty, "H3 M2 S3 M5 H5", "Biomedical Engineer Manager", "tracker", {"workflow": "DEVICE_FAILURE", "field": "device_id"}),
        _gap("care_missed_session", "CARE", "Therapy", "High", "Missed session with no recovery plan", missed, "H2 H1 H4 H6 H5", "Patient Care Coordinator", "coordination", {"workflow": "MISSED_THERAPY", "field": "session_id"}),
        _gap("care_open_risk", "CARE", "Risk", "High", "Open high-severity patient risk", risk, "H1 H5", "Nurse", "patients"),
        _gap("care_nurse_absent", "CARE", "Staffing", "Medium", "Patient's nurse is not active", leave, "H6 C5", "Head Nurse", "workforce"),
        _gap("care_nurse_full", "CARE", "Capacity", "Medium", "Nurse at or over capacity", load, "H6", "Head Nurse", "workforce"),
        _gap("care_decision_late", "CARE", "Decisions", "Medium", "Decision waiting over 30 minutes", late, "C2 C5", "Head Nurse", "workflows"),
        _gap("care_supply", "CARE", "Supplies", "Medium", "Patient supply close to running out", supply, "S2", "Logistics Manager", "supply"),
        _gap("care_stale_device", "CARE", "Discharge", "Low", "Device still linked after discharge", stale, "S1 H3", "Biomedical Engineer Manager", "tracker")]


def device(cur, h: str | None) -> list[dict]:
    H = (h, h)
    ds = devices(cur, "(%s::text IS NULL OR d.hospital_id=%s)", H)
    asof = scalar(cur, "SELECT max(telemetry_timestamp_utc) FROM medical_devices")
    item = lambda d, why: {"id": d["device_id"], "label": f"{d['device_type']} {d['device_id']} · {why}"}  # noqa: E731
    recalled = [{"id": d["recall_case_id"], "label": f"{d['device_type']} {d['device_id']} · {d['recall_case_id']} · {d['zone_label']}"} for d in ds if d["recall_case_id"] and d["zone"] != "QUARANTINE"]
    unsafe = [item(d, d["blocks"][0]) for d in ds if not d["ready"] and d["zone"].endswith(":store")]
    untracked = [item(d, d["operational_status"]) for d in ds if d["operational_status"] != "Operational" and not d["open_ticket_id"]]
    overdue = [item(d, f"due {d['next_maintenance_due']}") for d in ds if any("overdue" in b for b in d["blocks"]) and not d["open_ticket_id"]]
    silent = [item(d, f"last reading {d['telemetry_timestamp_utc']:%d %b %H:%M}") for d in ds if (asof - d["telemetry_timestamp_utc"]).total_seconds() > 86400]
    battery = [item(d, f"battery {d['battery_percent']}%") for d in ds if d["battery_percent"] < 20]
    ts = rows(cur, f"SELECT t.* FROM service_tickets t WHERE {NON_CLOSED_TICKET} AND (%s::text IS NULL OR t.hospital_id=%s)", H)
    risky = [{"id": t["ticket_id"], "label": f"{t['ticket_id']} · {t['device_id']} · {s['minutes_left']} min left"} for t in ts if (s := sla(t))["sla_state"] in ("at_risk", "breached")]
    stock = rows(cur, "SELECT i.inventory_id id,i.item_name||' · '||d.name||' · '||i.available_qty||' of '||i.reorder_threshold label FROM inventory i JOIN distribution_centers d USING (distribution_center_id) WHERE i.available_qty<=i.reorder_threshold AND NOT EXISTS (SELECT 1 FROM cc_requisitions r WHERE r.inventory_id=i.inventory_id AND r.status IN ('need_approval','order_approval','ordered'))")
    late = rows(cur, f"SELECT s.shipment_id id,s.shipment_id||' · '||s.supply_category||' · '||s.priority label FROM logistics_shipments s WHERE {OPEN_SHIPMENT} AND s.shipment_status IN ('Delayed','Exception') AND s.estimated_delivery_utc>NOW()-INTERVAL '2 days' AND (%s::text IS NULL OR s.destination_hospital_id=%s) ORDER BY s.estimated_delivery_utc LIMIT 40", H)
    labels = rows(cur, "SELECT r.recall_case_id id,r.recall_case_id||' · recall says '||r.manufacturer||' '||r.model||', record says '||d.manufacturer||' '||d.model label FROM recall_cases r JOIN medical_devices d USING (device_id) WHERE (r.manufacturer,r.model)<>(d.manufacturer,d.model) AND (%s::text IS NULL OR d.hospital_id=%s)", H)
    return [
        _gap("dev_recall_zone", "DEVICE", "Recall", "Critical", "Recalled device outside quarantine", recalled, "M3 S3 M5 C5", "Biomedical Engineer Manager", "missions", {"workflow": "DEVICE_RECALL", "field": "recall_case_id"}),
        _gap("dev_sla", "DEVICE", "Service", "High", "Work order at risk or past its SLA", risky, "M6 M5", "Vendor Service Manager", "work-orders"),
        _gap("dev_unserviced", "DEVICE", "Health", "High", "Device down with no service ticket", untracked, "M2 M4 M5 H5", "Biomedical Engineer Manager", "missions", {"workflow": "DEVICE_FAILURE", "field": "device_id"}),
        _gap("dev_unsafe_store", "DEVICE", "Zones", "High", "Device that is not ready is in a clean store", unsafe, "S3 M2", "Biomedical Engineer Manager", "gis"),
        _gap("dev_overdue", "DEVICE", "Maintenance", "Medium", "Maintenance overdue with no ticket", overdue, "M4 M5", "Biomedical Engineer Manager", "forecast"),
        _gap("dev_silent", "DEVICE", "Telemetry", "Medium", "Telemetry older than 24 hours", silent, "M2 S3", "Biomedical Engineer Manager", "gis"),
        _gap("dev_stock", "DEVICE", "Supply", "Medium", "Stock below reorder point, nothing ordered", stock, "S2", "Logistics Manager", "procurement"),
        _gap("dev_shipments", "DEVICE", "Delivery", "Medium", "Delayed shipment in the live window", late, "S2 S4 S3", "Logistics Manager", "shipments"),
        _gap("dev_battery", "DEVICE", "Battery", "Low", "Battery below 20%", battery, "M2", "Biomedical Engineer Manager", "asset-health"),
        _gap("dev_labels", "DEVICE", "Data", "Low", "Recall label differs from the device record", labels, "S1 M1", "Biomedical Engineer Manager", "service")]


def readiness(gaps: list[dict]) -> int:
    """100 minus a fixed penalty per open gap type. A planning aid, not a clinical score."""
    return max(0, 100 - sum({"Critical": 18, "High": 11, "Medium": 6, "Low": 3}.get(g["severity"], 0) for g in gaps))
