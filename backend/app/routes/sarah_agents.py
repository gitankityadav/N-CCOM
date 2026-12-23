"""Read-only Sarah agent workspaces backed by the existing Care Compass PostgreSQL schema."""
from __future__ import annotations

from typing import Any
from fastapi import APIRouter, HTTPException, Request
from psycopg.rows import dict_row

from app.auth import get_actor
from app.database import get_db_pool

router = APIRouter(prefix="/api/sarah", tags=["Sarah AI Agents"])

AGENTS = {
    "PATIENT_CARE", "CLINICAL_ALERT", "CARE_PLANNING",
    "HANDOVER", "OPERATIONS_COPILOT",
}


def _require_head_nurse(request: Request) -> dict[str, Any]:
    actor = get_actor(request)
    if actor.get("role") != "Head Nurse" or actor.get("employeeId") != "NUR0001":
        raise HTTPException(status_code=403, detail="Sarah agent workspaces are restricted to Emily Carter (NUR0001).")
    return actor


def _records(cursor, sql: str, params: tuple = (), limit: int = 100):
    cursor.execute(sql, params)
    rows = cursor.fetchall()
    return [row["record"] for row in rows[:limit]]


@router.get("/agents/{agent_code}")
def get_agent_workspace(agent_code: str, request: Request):
    _require_head_nurse(request)
    code = agent_code.strip().upper()
    if code not in AGENTS:
        raise HTTPException(status_code=404, detail="Unknown Sarah agent.")
    with get_db_pool().connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        if code == "PATIENT_CARE":
            data = _records(cur, """
                SELECT to_jsonb(p) AS record FROM public.patients p
                WHERE LOWER(COALESCE(p.discharge_status,'')) NOT IN ('discharged','closed','inactive')
                ORDER BY CASE UPPER(COALESCE(p.acuity_level,'')) WHEN 'CRITICAL' THEN 0 WHEN 'HIGH' THEN 1 WHEN 'MODERATE' THEN 2 ELSE 3 END,
                         p.risk_score DESC NULLS LAST LIMIT 100
            """)
            return {"agent": code, "mode": "read_only", "summary": {"patients": len(data)}, "records": data,
                    "notice": "Risk ordering is a coordination aid, not clinical triage or a diagnosis."}

        if code == "CLINICAL_ALERT":
            risks = _records(cur, """
                SELECT to_jsonb(r) AS record FROM public.risk_register r
                WHERE LOWER(COALESCE(r.status,'')) NOT IN ('resolved','closed','inactive')
                ORDER BY CASE UPPER(COALESCE(r.severity,'')) WHEN 'CRITICAL' THEN 0 WHEN 'HIGH' THEN 1 ELSE 2 END LIMIT 100
            """)
            alarms = _records(cur, """
                SELECT to_jsonb(a) AS record FROM public.device_alarms a
                WHERE LOWER(COALESCE(a.status,'')) NOT IN ('resolved','closed','cleared','complete','completed')
                LIMIT 100
            """)
            return {"agent": code, "mode": "read_only", "summary": {"open_risk_items": len(risks), "open_device_alarms": len(alarms)},
                    "sections": [{"name": "Open risk register items", "records": risks},
                                 {"name": "Open device alarms", "records": alarms}],
                    "notice": "Alerts are operational signals for qualified clinical review; they do not diagnose or prescribe."}

        if code == "CARE_PLANNING":
            sessions = _records(cur, """
                SELECT to_jsonb(t) AS record FROM public.therapy_sessions t
                WHERE LOWER(COALESCE(t.session_status,'')) NOT IN ('completed','cancelled','canceled')
                ORDER BY t.scheduled_datetime_utc NULLS LAST LIMIT 100
            """)
            return {"agent": code, "mode": "read_only", "summary": {"open_or_pending_sessions": len(sessions)},
                    "records": sessions,
                    "notice": "Displays recorded therapy activities and pending work. Care-plan changes must be made by authorised clinicians in the approved workflow."}

        if code == "HANDOVER":
            patients = _records(cur, """
                SELECT to_jsonb(p) AS record FROM public.patients p
                WHERE LOWER(COALESCE(p.discharge_status,'')) NOT IN ('discharged','closed','inactive')
                ORDER BY CASE UPPER(COALESCE(p.acuity_level,'')) WHEN 'CRITICAL' THEN 0 WHEN 'HIGH' THEN 1 ELSE 2 END,
                         p.risk_score DESC NULLS LAST LIMIT 100
            """)
            sessions = _records(cur, """
                SELECT to_jsonb(t) AS record FROM public.therapy_sessions t
                WHERE LOWER(COALESCE(t.session_status,'')) NOT IN ('completed','cancelled','canceled')
                ORDER BY t.scheduled_datetime_utc NULLS LAST LIMIT 100
            """)
            alarms = _records(cur, """
                SELECT to_jsonb(a) AS record FROM public.device_alarms a
                WHERE LOWER(COALESCE(a.status,'')) NOT IN ('resolved','closed','cleared','complete','completed') LIMIT 100
            """)
            return {"agent": code, "mode": "read_only",
                    "summary": {"active_patients": len(patients), "pending_therapy_sessions": len(sessions), "open_device_alarms": len(alarms)},
                    "sections": [{"name": "Active patient census", "records": patients},
                                 {"name": "Pending therapy sessions", "records": sessions},
                                 {"name": "Open device alarms", "records": alarms}],
                    "notice": "Handover preparation summary only. Receiving and sending staff must verify and acknowledge handover through the approved clinical process."}

        counts = {}
        for label, table in [
            ("patients", "patients"), ("nurses", "nurses"),
            ("total_nurse_patient_assignments", "nurse_patient_assignment"),
            ("total_device_alarms", "device_alarms"),
            ("total_therapy_sessions", "therapy_sessions"),
            ("total_risk_register_items", "risk_register"),
            ("total_service_tickets", "service_tickets"),
            ("total_work_orders", "work_orders"),
        ]:
            cur.execute(f"SELECT COUNT(*) AS n FROM public.{table}")
            counts[label] = int(cur.fetchone()["n"])
        return {"agent": code, "mode": "read_only", "summary": counts,
                "notice": "Operational snapshot from existing PostgreSQL tables. Counts are not forecasts; verify source records before taking action."}
