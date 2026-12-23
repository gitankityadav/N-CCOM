from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import HTTPException

from app.permissions import readable_tables, require_read


H1_TABLES = [
    "patients",
    "risk_register",
    "therapy_sessions",
    "device_patient_assignment",
    "device_alarms",
    "medical_devices",
]
TERMINAL_RISK_STATUSES = ("resolved", "closed", "inactive")
TERMINAL_SESSION_STATUSES = ("completed", "cancelled", "canceled")
TERMINAL_ALARM_STATUSES = ("resolved", "closed", "cleared", "complete", "completed")


def assert_patient_access(cursor: Any, actor: dict[str, Any], patient_id: str) -> dict[str, Any]:
    require_read(actor, "patients", H1_TABLES)
    require_read(actor, "risk_register", H1_TABLES)
    if actor.get("role") == "Nurse":
        cursor.execute(
            """
            SELECT p.patient_id,p.acuity_level,p.risk_score,p.discharge_status,
              COALESCE(to_jsonb(p)->>'updated_at',
                       to_jsonb(p)->>'updated_datetime_utc') AS observed_at
            FROM public.patients p
            WHERE p.patient_id=%s AND (
              p.assigned_nurse_id=%s OR EXISTS (
                SELECT 1 FROM public.nurse_patient_assignment a
                WHERE a.patient_id=p.patient_id AND a.nurse_id=%s AND a.active_status=TRUE
              )
            )
            """,
            (patient_id, actor.get("nurseId"), actor.get("nurseId")),
        )
    else:
        cursor.execute(
            """
            SELECT p.patient_id,p.acuity_level,p.risk_score,p.discharge_status,
              COALESCE(to_jsonb(p)->>'updated_at',
                       to_jsonb(p)->>'updated_datetime_utc') AS observed_at
            FROM public.patients p WHERE p.patient_id=%s
            """,
            (patient_id,),
        )
    patient = cursor.fetchone()
    if not patient:
        raise HTTPException(status_code=404, detail={"error": "Patient not found"})
    if str(patient.get("discharge_status") or "").strip().casefold() in {"discharged", "closed", "inactive"}:
        raise HTTPException(status_code=409, detail={"error": "Assessment is unavailable for an inactive or discharged patient"})
    return patient


def retrieve_patient_context(
    cursor: Any,
    actor: dict[str, Any],
    patient_id: str,
    assessment_id: UUID,
) -> dict[str, Any]:
    patient = assert_patient_access(cursor, actor, patient_id)
    cursor.execute(
        """
        SELECT r.risk_id,r.risk_type,r.severity,r.status,
          COALESCE(to_jsonb(r)->>'event_datetime_utc',
                   to_jsonb(r)->>'created_at',
                   to_jsonb(r)->>'updated_at') AS observed_at
        FROM public.risk_register r
        WHERE r.patient_id=%s
          AND LOWER(COALESCE(r.status,'')) NOT IN (%s,%s,%s)
        ORDER BY r.risk_id
        """,
        (patient_id, *TERMINAL_RISK_STATUSES),
    )
    risk_register = cursor.fetchall()
    available = set(readable_tables(actor, H1_TABLES))
    warnings: list[str] = []

    therapy_sessions: list[dict[str, Any]] = []
    if "therapy_sessions" in available:
        cursor.execute(
            """
            SELECT t.session_id,t.scheduled_datetime_utc,t.session_status
            FROM public.therapy_sessions t
            WHERE t.patient_id=%s
              AND LOWER(COALESCE(t.session_status,'')) NOT IN (%s,%s,%s)
            ORDER BY t.scheduled_datetime_utc NULLS LAST,t.session_id
            """,
            (patient_id, *TERMINAL_SESSION_STATUSES),
        )
        therapy_sessions = cursor.fetchall()
    else:
        warnings.append("Therapy records are not available under this role's read policy.")

    device_alarms: list[dict[str, Any]] = []
    if {"device_patient_assignment", "device_alarms"}.issubset(available):
        cursor.execute(
            """
            SELECT a.alarm_id,a.device_id,a.alarm_type,a.severity,a.status,a.triggered_datetime_utc
            FROM public.device_alarms a
            JOIN public.device_patient_assignment dpa ON dpa.device_id=a.device_id
            WHERE dpa.patient_id=%s AND dpa.active_status=TRUE
              AND LOWER(COALESCE(a.status,'')) NOT IN (%s,%s,%s,%s,%s)
            ORDER BY a.triggered_datetime_utc DESC NULLS LAST,a.alarm_id
            """,
            (patient_id, *TERMINAL_ALARM_STATUSES),
        )
        device_alarms = cursor.fetchall()
    else:
        warnings.append("Patient-linked device alarms are not available under this role's read policy.")

    return {
        "assessment_id": assessment_id,
        "patient": patient,
        "risk_register": risk_register,
        "therapy_sessions": therapy_sessions,
        "device_alarms": device_alarms,
        "data_quality_warnings": warnings,
    }


def reviewable_assessment_exists(cursor: Any, patient_id: str, assessment_id: UUID) -> bool:
    cursor.execute(
        """
        SELECT 1 FROM public.audit_log
        WHERE entity_type='h1_assessment' AND entity_id=%s
          AND action='H1_ASSESSMENT_CREATED'
          AND CASE
                WHEN entity_type='h1_assessment' AND action='H1_ASSESSMENT_CREATED'
                THEN previous_value::jsonb->>'assessment_id'
                ELSE NULL
              END=%s
        LIMIT 1
        """,
        (patient_id, str(assessment_id)),
    )
    return cursor.fetchone() is not None
