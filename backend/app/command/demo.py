"""Demonstration window: a small, clearly labelled set of current synthetic records.

The approved workbook ends in autumn 2026, so without this there would be no upcoming visit, live SLA or inbound
shipment. Every row carries scenario_id='DEMO'. Topping up adds new rows only; it never edits workbook records.
"""
from __future__ import annotations

from datetime import timedelta

from app.command.core import DEMO, audit, new_id, one, rows, scalar, utcnow

HOSPITAL = "HOSP0034"
NURSE = "NUR00380"
BEDSIDE_DEVICE, BEDSIDE_PATIENT = "DEV000582", "PAT002108"   # working ventilator the nurse can report as failed
RECALL_DEVICE = "DEV001064"   # infusion pump in use by a patient of the demonstration nurse


def ensure_demo_window(cur, actor="Care Compass demo window", force: bool = False) -> dict:
    # Serialise concurrent callers (for example, a scheduler and an administrator).
    cur.execute("SELECT pg_advisory_xact_lock(740034)")
    if not one(cur, "SELECT 1 FROM hospitals WHERE hospital_id=%s", (HOSPITAL,)):
        return {"status": "skipped", "reason": "demonstration hospital is not in this database"}
    now, added = utcnow(), {"sessions": 0, "shipments": 0, "tickets": 0, "recalls": 0, "assignments": 0}
    cur.execute("SET CONSTRAINTS ALL DEFERRED")
    upcoming = scalar(cur, "SELECT count(*) FROM therapy_sessions WHERE scenario_id=%s AND session_status='Scheduled' AND scheduled_datetime_utc>NOW()", (DEMO,))
    if upcoming < (12 if force else 6):
        pts = rows(cur, """SELECT p.patient_id,p.assigned_nurse_id,e.therapy_episode_id FROM patients p JOIN therapy_episodes e USING (patient_id)
            WHERE p.hospital_id=%s AND p.discharge_status<>'Discharged' AND e.status='Active' ORDER BY (p.assigned_nurse_id=%s) DESC,p.patient_id LIMIT 24""", (HOSPITAL, NURSE))
        for i, p in enumerate(pts):
            plan = [(-26 - i, "Missed" if i % 4 == 0 else "Completed", "Home visit")]
            plan.append((2 + i * 2.5, "Scheduled", "Home visit" if i % 3 else "Remote"))
            for hours, status, mode in plan:
                cur.execute("INSERT INTO therapy_sessions VALUES (%s,%s,%s,%s,%s,%s,%s)", (new_id("DSE"), p["therapy_episode_id"], p["patient_id"], now + timedelta(hours=hours), status, mode, DEMO))
                added["sessions"] += 1
    live = scalar(cur, "SELECT count(*) FROM logistics_shipments WHERE scenario_id=%s AND shipment_status<>'Delivered' AND estimated_delivery_utc>NOW()", (DEMO,))
    if live < (4 if force else 3):
        nearby = rows(cur, "SELECT * FROM hospitals WHERE hospital_id=%s OR city IN ('Boston','Worcester') ORDER BY hospital_id=%s DESC,hospital_id LIMIT 4", (HOSPITAL, HOSPITAL))
        items = [("IV fluids", 60, "cases", "Critical", "Delayed"), ("Infusion sets", 80, "boxes", "Urgent", "At Distribution Center"), ("Oxygen tubing", 90, "boxes", "Critical", "In Transit"),
                 ("Dressings", 70, "boxes", "Routine", "At Distribution Center"), ("Syringes", 50, "boxes", "Urgent", "Delayed"), ("Masks", 40, "boxes", "Routine", "In Transit")]
        dcs = {d["distribution_center_id"]: d for d in rows(cur, "SELECT * FROM distribution_centers")}
        for i, (item, qty, unit, prio, status) in enumerate(items):
            h, dc = nearby[i % len(nearby)], dcs["DC008" if i % 2 else "DC001"]
            sup = one(cur, "SELECT * FROM suppliers ORDER BY supplier_id OFFSET %s LIMIT 1", (i,))
            sid = new_id("DSH")
            cur.execute("""INSERT INTO logistics_shipments VALUES (%s,%s,%s,%s,%s,'00000',%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,NULL,FALSE,%s,%s,%s,%s)""",
                        (sid, h["hospital_id"], sup["supplier_name"], dc["city"], dc["state"], h["city"], h["state"], h["zip_code"], item, "Demonstration replenishment", qty, unit, prio, status,
                         f"DEMO-{sid[-9:]}", now - timedelta(hours=10), now + timedelta(hours=6 + i * 7), h["hospital_id"], dc["distribution_center_id"], sup["supplier_id"], DEMO))
            cur.execute("INSERT INTO shipment_events VALUES (%s,%s,%s,%s,'Demo window',%s)", (new_id("DEV"), sid, status, now - timedelta(hours=2), DEMO))
            added["shipments"] += 1
    open_tickets = scalar(cur, "SELECT count(*) FROM service_tickets WHERE scenario_id=%s AND LOWER(status) NOT IN ('closed','verified','resolved')", (DEMO,))
    if open_tickets < (2 if force else 1):
        plan = [("DEV000572", "Performance degradation", "High", "Identified", 8, 1), ("DEV001983", "Battery degradation", "Critical", "Assigned", 4, 2.6), ("DEV001031", "Connectivity loss", "Medium", "On Site", 24, 5)]
        for dev, kind, sev, status, sla_h, age in plan:
            if one(cur, "SELECT 1 FROM service_tickets WHERE device_id=%s AND LOWER(status) NOT IN ('closed','verified','resolved')", (dev,)) or not one(cur, "SELECT 1 FROM medical_devices WHERE device_id=%s AND hospital_id=%s", (dev, HOSPITAL)):
                continue
            t0, alarm, ticket = now - timedelta(hours=age), new_id("DAL"), new_id("DTK")
            cur.execute("INSERT INTO device_alarms VALUES (%s,%s,%s,%s,%s,%s,'Acknowledged',%s,%s)", (alarm, dev, HOSPITAL, t0, kind, sev, ticket, DEMO))
            cur.execute("INSERT INTO service_tickets VALUES (%s,%s,%s,%s,%s,%s,%s,'TEC012',%s,%s)", (ticket, dev, alarm, HOSPITAL, t0, "P1" if sev == "Critical" else "P2", status, sla_h, DEMO))
            cur.execute("INSERT INTO work_orders(work_order_id,ticket_id,technician_id,status,created_date_utc,dispatch_date_utc,scenario_id) VALUES (%s,%s,'TEC012',%s,%s,%s,%s)",
                        (new_id("DWO"), ticket, "In Progress" if status == "On Site" else "Open", t0, t0 + timedelta(hours=1) if status == "On Site" else None, DEMO))
            cur.execute("INSERT INTO ticket_status_history VALUES (%s,%s,%s,%s,'TEC012',%s)", (new_id("DTS"), ticket, status, t0, DEMO))
            added["tickets"] += 1
    past = scalar(cur, "SELECT count(*) FROM recall_cases WHERE scenario_id=%s", (DEMO,))
    if not past or (force and not one(cur, "SELECT 1 FROM recall_cases WHERE scenario_id=%s AND status='Open'", (DEMO,))):
        # First the planned pump; on a later refresh, another pump or device that a patient is using.
        d = one(cur, """SELECT d.* FROM medical_devices d WHERE d.hospital_id=%s AND EXISTS (SELECT 1 FROM device_patient_assignment a WHERE a.device_id=d.device_id AND a.active_status)
            AND NOT EXISTS (SELECT 1 FROM recall_cases r WHERE r.device_id=d.device_id AND r.status<>'Closed') AND NOT EXISTS (SELECT 1 FROM service_tickets t WHERE t.device_id=d.device_id AND LOWER(t.status) NOT IN ('closed','verified','resolved'))
            ORDER BY (d.device_id=%s) DESC,EXISTS (SELECT 1 FROM device_patient_assignment a JOIN patients p USING (patient_id) WHERE a.device_id=d.device_id AND a.active_status AND p.assigned_nurse_id=%s) DESC,(d.device_type='Infusion Pump') DESC,d.device_id LIMIT 1""", (HOSPITAL, RECALL_DEVICE, NURSE))
        if d:
            cur.execute("INSERT INTO recall_cases VALUES (%s,%s,%s,%s,'FW-2026.04','DEMO-RECALL','High','Remove from use, quarantine and provide a replacement','Open',%s)", (new_id("DRC"), d["device_id"], d["manufacturer"], d["model"], DEMO))
            added["recalls"] += 1
    if not one(cur, "SELECT 1 FROM device_patient_assignment WHERE scenario_id=%s OR (device_id=%s AND active_status) OR (patient_id=%s AND active_status)", (DEMO, BEDSIDE_DEVICE, BEDSIDE_PATIENT)) \
            and one(cur, "SELECT 1 FROM medical_devices WHERE device_id=%s AND hospital_id=%s AND operational_status='Operational'", (BEDSIDE_DEVICE, HOSPITAL)) \
            and one(cur, "SELECT 1 FROM patients WHERE patient_id=%s AND assigned_nurse_id=%s", (BEDSIDE_PATIENT, NURSE)):
        cur.execute("INSERT INTO device_patient_assignment VALUES (%s,%s,%s,%s,NOW(),NULL,TRUE,'Demonstration assignment',%s)", (new_id("DDA"), BEDSIDE_DEVICE, BEDSIDE_PATIENT, HOSPITAL, DEMO))
        cur.execute("INSERT INTO cc_device_placement(device_id,zone,updated_by) VALUES (%s,'ICU:bed','Demo window') ON CONFLICT (device_id) DO UPDATE SET zone=EXCLUDED.zone,updated_by=EXCLUDED.updated_by,updated_at=NOW()", (BEDSIDE_DEVICE,))
        added["assignments"] += 1
    if any(added.values()):
        audit(cur, actor, "demo_window", HOSPITAL, "DEMO_WINDOW_TOPPED_UP", {}, added)
    return {"status": "ready", "added": added}
