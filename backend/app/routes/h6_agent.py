"""Live, explainable H6 nurse recommendations and Head Nurse-approved assignments."""
from __future__ import annotations

import json
import logging
import math
import secrets
import time
import uuid
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request, Body, Response
from starlette.background import BackgroundTask
from typing import Literal
from pydantic import BaseModel, Field
from psycopg.rows import dict_row

from app.auth import get_actor
from app.config import get_settings
from app.database import get_db_pool
from app.diagnostics import log_stage, safe_error_fields
from app.permissions import actor_label

router = APIRouter(prefix="/api/h6", tags=["H6 Nurse Agent"])
H6_SCENARIO = "H6_NURSE_AGENT"
diagnostic_log = logging.getLogger("care_compass.h6.diagnostics")


def _finish_h6_success_response(request_id: str, request_started: float, serialization_started: float) -> None:
    log_stage(diagnostic_log, request_id, "final_response_serialization", "end",
              started_at=serialization_started, http_status=200)
    log_stage(diagnostic_log, request_id, "request_entry", "end",
              started_at=request_started, http_status=200)


class H6ExplainMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=5000)


class H6ExplainBody(BaseModel):
    patient_id: str = Field(min_length=1, max_length=80)
    specialty: str = Field(min_length=1, max_length=100)
    messages: list[H6ExplainMessage] = Field(min_length=1, max_length=16)


def _require_head_nurse(request: Request) -> dict[str, Any]:
    actor = get_actor(request)
    if actor.get("role") != "Head Nurse" or actor.get("employeeId") != "NUR0001":
        raise HTTPException(status_code=403, detail={"error": "Only Emily Carter, the authenticated Head Nurse, can access H6 recommendations or decisions"})
    return actor


def _audit(cursor, actor, entity_type, entity_id, action, previous, new):
    cursor.execute("""
        INSERT INTO public.audit_log
          (audit_id,event_datetime_utc,entity_type,entity_id,action,previous_value,new_value,performed_by,scenario_id)
        VALUES (%s,NOW(),%s,%s,%s,%s,%s,%s,%s)
    """, (f"AUD-{int(time.time()*1000)}-{secrets.token_hex(3)}", entity_type,
          str(entity_id), action, json.dumps(previous, default=str),
          json.dumps(new, default=str), actor_label(actor), H6_SCENARIO))


def _recommendations(cursor, patient_id: str, specialty: str):
    cursor.execute("""
        SELECT p.patient_id,p.hospital_id,p.assigned_nurse_id,p.first_name,p.last_name,
               p.primary_condition,p.encounter_type,p.acuity_level,p.risk_score,p.discharge_status
        FROM public.patients p WHERE p.patient_id=%s
    """, (patient_id,))
    patient = cursor.fetchone()
    if not patient:
        raise HTTPException(status_code=404, detail={"error": "Patient not found"})
    if str(patient.get("discharge_status", "")).strip().lower() in {"discharged", "closed", "inactive"}:
        raise HTTPException(status_code=409, detail={"error": "H6 recommendations are unavailable for an inactive or discharged patient"})

    cursor.execute("""
        SELECT nurse_id,full_name,specialty,shift,employment_status,
               patient_assignment_capacity,current_patient_load,hospital_id
        FROM public.nurses WHERE hospital_id=%s ORDER BY nurse_id
    """, (patient["hospital_id"],))
    nurses = cursor.fetchall()
    cursor.execute("""
        SELECT nurse_id,COUNT(*) AS active_assignment_count
        FROM public.nurse_patient_assignment WHERE active_status=TRUE
        GROUP BY nurse_id
    """)
    loads = {r["nurse_id"]: int(r["active_assignment_count"]) for r in cursor.fetchall()}
    cursor.execute("""
        SELECT nurse_id FROM public.nurse_patient_assignment
        WHERE patient_id=%s AND active_status=TRUE ORDER BY nurse_id
    """, (patient_id,))
    current = [r["nurse_id"] for r in cursor.fetchall()]

    cursor.execute("""
        SELECT COUNT(*) AS n FROM public.therapy_sessions
        WHERE patient_id=%s AND scheduled_datetime_utc<NOW()
          AND LOWER(COALESCE(session_status,'')) NOT IN ('completed','cancelled','canceled')
    """, (patient_id,))
    overdue = int(cursor.fetchone()["n"])
    cursor.execute("""
        SELECT COUNT(*) AS n FROM public.device_alarms da
        JOIN public.device_patient_assignment dpa ON dpa.device_id=da.device_id
        WHERE dpa.patient_id=%s AND dpa.active_status=TRUE
          AND LOWER(COALESCE(da.status,'')) NOT IN ('resolved','closed','cleared','complete','completed')
    """, (patient_id,))
    alarms = int(cursor.fetchone()["n"])
    cursor.execute("""
        SELECT COUNT(*) AS n FROM public.risk_register
        WHERE patient_id=%s AND LOWER(COALESCE(status,'')) NOT IN ('resolved','closed','inactive')
          AND UPPER(COALESCE(severity,'')) IN ('HIGH','CRITICAL')
    """, (patient_id,))
    high_risk_register = int(cursor.fetchone()["n"])

    eligible, excluded = [], []
    requested = specialty.strip().casefold()
    for nurse in nurses:
        name = nurse["full_name"]
        status = str(nurse.get("employment_status") or "").strip().casefold()
        if status != "active":
            excluded.append({"nurse_id": nurse["nurse_id"], "nurse_name": name, "reason": f"availability status is {nurse.get('employment_status') or 'unknown'}"})
            continue
        nurse_specialty = str(nurse.get("specialty") or "").strip()
        if not nurse_specialty or nurse_specialty.casefold() != requested:
            excluded.append({"nurse_id": nurse["nurse_id"], "nurse_name": name, "reason": "specialty mismatch"})
            continue
        capacity = max(0, int(nurse.get("patient_assignment_capacity") or 0))
        load = max(max(0, int(nurse.get("current_patient_load") or 0)), loads.get(nurse["nurse_id"], 0))
        if capacity <= 0 or load >= capacity:
            excluded.append({"nurse_id": nurse["nurse_id"], "nurse_name": name, "reason": "at capacity"})
            continue
        remaining = capacity - load
        continuity = 30 if nurse["nurse_id"] in current else 0
        spare_capacity = (remaining / capacity) * 25
        reasons = [f"specialty match: {nurse_specialty}", f"available capacity: {remaining} slot(s)"]
        if continuity:
            reasons.append("continuity of care: +30")
        # The tested H6 score includes proximity when coordinates exist. The live
        # schema has no patient/nurse coordinates, so no distance score is fabricated.
        flags = []
        acuity = str(patient.get("acuity_level") or "").upper()
        if acuity in {"HIGH", "CRITICAL"} or high_risk_register:
            flags.append("High/critical patient risk flag: coordinator review context only")
        if overdue:
            flags.append(f"{overdue} overdue therapy session(s)")
        if alarms:
            flags.append(f"{alarms} open device alarm(s)")
        eligible.append({
            "nurse_id": nurse["nurse_id"], "nurse_name": name, "specialty": nurse_specialty,
            "shift": nurse.get("shift"), "score": round(continuity + spare_capacity, 2),
            "reasons": reasons, "patient_context_flags": flags,
            "remaining_capacity": remaining, "current_load": load, "capacity": capacity,
            "is_current_assignment": nurse["nurse_id"] in current,
        })
    eligible.sort(key=lambda x: (-x["score"], x["nurse_id"]))
    return {
        "patient": {
            "patient_id": patient["patient_id"],
            "name": " ".join(filter(None, [patient.get("first_name"), patient.get("last_name")])),
            "hospital_id": patient["hospital_id"],
            "primary_condition": patient.get("primary_condition"),
            "encounter_type": patient.get("encounter_type"),
            "acuity_level": patient.get("acuity_level"),
            "risk_score": float(patient["risk_score"]) if patient.get("risk_score") is not None else None,
            "current_nurse_id": patient.get("assigned_nurse_id"),
        },
        "requested_specialty": specialty,
        "ranked_candidates": eligible,
        "excluded_candidates": excluded,
        "patient_context": {"overdue_sessions": overdue, "open_device_alarms": alarms, "high_risk_register_entries": high_risk_register},
        "limitations": [
            "Distance and travel time were omitted because this schema has no patient or nurse coordinates.",
            "Shift is shown for context, but the schema has no scheduled visit hour or shift-hour boundaries to validate against.",
            "Care specialty is selected by Emily Carter from recorded nurse specialties; H6 does not infer a clinical specialty from diagnosis.",
            "Risk, therapy, and device flags are context for human review and do not provide clinical triage.",
        ],
    }


def _deterministic_explanation_evidence(ranked_candidates: list[dict[str, Any]]) -> dict[str, Any]:
    """Return backend-owned top-candidate facts for the Sarah response renderer."""
    candidates = []
    for index, candidate in enumerate(ranked_candidates[:2]):
        score = candidate.get("score")
        candidates.append({
            "rank": index + 1,
            "nurse_name": candidate.get("nurse_name") or "Name not recorded",
            "score": score,
            "score_display": str(score) if score is not None else "Not recorded",
            "reasons": candidate.get("reasons") or [],
        })
    return {"ranked_candidates": candidates, "total_ranked_candidates": len(ranked_candidates)}


@router.get("/specialties")
def specialties(request: Request):
    _require_head_nurse(request)
    with get_db_pool().connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT DISTINCT specialty FROM public.nurses WHERE NULLIF(TRIM(specialty),'') IS NOT NULL ORDER BY specialty")
        return {"specialties": [r["specialty"] for r in cur.fetchall()]}


@router.get("/recommendations")
def recommendations(request: Request, patient_id: str = Query(min_length=1), specialty: str = Query(min_length=1)):
    _require_head_nurse(request)
    with get_db_pool().connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        return _recommendations(cur, patient_id, specialty)


@router.post("/explain")
def explain_recommendations(body: H6ExplainBody, request: Request, response: Response):
    """Explain a fresh deterministic H6 ranking; never approves or mutates assignments."""
    request_state = getattr(request, "state", None)
    route_started = getattr(request_state, "h6_diagnostic_started_at", None) or time.perf_counter()
    request_id = getattr(request_state, "h6_diagnostic_request_id", None) or uuid.uuid4().hex
    response.headers["X-Request-ID"] = request_id
    dispatch_started = time.perf_counter()
    log_stage(diagnostic_log, request_id, "handler_dispatch", "start")
    try:
        _require_head_nurse(request)
        settings = get_settings()
        if not settings.carecompass_enable_gemini or not settings.gemini_provider_configured:
            provider = "Vertex AI" if settings.google_genai_use_vertexai else "Gemini Developer API"
            requirement = (
                "VERTEX_API_KEY (express mode) or project, location and runtime credentials"
                if settings.google_genai_use_vertexai else "a server-side GEMINI_API_KEY"
            )
            raise HTTPException(status_code=503, detail={"error": f"{provider} is not ready. Verify {requirement} and GEMINI_MODEL."})
        if settings.carecompass_local_database_only and not settings.gemini_enabled_for_local:
            raise HTTPException(status_code=503, detail={"error": "Gemini explanations are disabled outside the configured isolated local database."})

        messages = [{"role": item.role, "content": item.content.strip()}
                    for item in body.messages[-16:] if item.content.strip()]
        if not messages or messages[-1]["role"] != "user":
            raise HTTPException(status_code=400, detail={"error": "The last H6 message must be a user question."})
    except HTTPException as exc:
        category = "authorization" if exc.status_code in {401, 403} else (
            "configuration" if exc.status_code == 503 else "invalid_request"
        )
        code = f"http_{exc.status_code}"
        log_stage(diagnostic_log, request_id, "handler_dispatch", "end",
                  started_at=dispatch_started, http_status=exc.status_code,
                  error_category=category, error_code=code)
        log_stage(diagnostic_log, request_id, "request_entry", "end",
                  started_at=route_started, http_status=exc.status_code,
                  error_category=category, error_code=code)
        raise
    except Exception as exc:
        _, category, code = safe_error_fields(exc)
        log_stage(diagnostic_log, request_id, "handler_dispatch", "end",
                  started_at=dispatch_started, http_status=500,
                  error_category=category, error_code=code)
        log_stage(diagnostic_log, request_id, "request_entry", "end",
                  started_at=route_started, http_status=500,
                  error_category=category, error_code=code)
        raise
    log_stage(diagnostic_log, request_id, "handler_dispatch", "end",
              started_at=dispatch_started)

    evidence_started = time.perf_counter()
    log_stage(diagnostic_log, request_id, "deterministic_evidence_retrieval", "start")
    try:
        with get_db_pool().connection() as conn, conn.cursor(row_factory=dict_row) as cur:
            ranking = _recommendations(cur, body.patient_id.strip(), body.specialty.strip())
    except HTTPException as exc:
        code = f"http_{exc.status_code}"
        log_stage(diagnostic_log, request_id, "deterministic_evidence_retrieval", "end",
                  started_at=evidence_started, http_status=exc.status_code,
                  error_category="evidence_unavailable", error_code=code)
        log_stage(diagnostic_log, request_id, "request_entry", "end",
                  started_at=route_started, http_status=exc.status_code,
                  error_category="evidence_unavailable", error_code=code)
        raise
    except Exception:
        log_stage(diagnostic_log, request_id, "deterministic_evidence_retrieval", "end",
                  started_at=evidence_started, http_status=500,
                  error_category="database_error", error_code="database_operation_failed")
        log_stage(diagnostic_log, request_id, "request_entry", "end",
                  started_at=route_started, http_status=500,
                  error_category="database_error", error_code="database_operation_failed")
        raise
    evidence_ms = (time.perf_counter() - evidence_started) * 1000
    log_stage(diagnostic_log, request_id, "deterministic_evidence_retrieval", "end",
              started_at=evidence_started)
    # Share only ranking evidence needed to explain candidates; exclude patient name,
    # condition and other clinical identifiers from model context.
    # Candidate rank and numeric score stay backend-owned. Gemini receives the
    # supporting facts, but not score values it could accidentally restate or alter.
    model_candidates = [
        {key: value for key, value in candidate.items() if key != "score"}
        for candidate in ranking["ranked_candidates"]
    ]
    evidence = {
        "requested_specialty": ranking["requested_specialty"],
        "ranked_candidates": model_candidates,
        "excluded_candidates": ranking["excluded_candidates"],
        "patient_context": ranking["patient_context"],
        "limitations": ranking["limitations"],
    }
    from app.gemini_provider import (
        GeminiProviderError, GeminiRateLimited, GeminiTimedOut, generate_with_tools, provider_api_key,
    )
    evidence_json = json.dumps(evidence, ensure_ascii=False, separators=(",", ":"), default=str)
    instruction = (
        "You are Sarah, explaining a freshly computed deterministic H6 ranking to the authenticated Head Nurse. "
        "The JSON evidence is the sole source of facts. Candidate eligibility and order are final deterministic H6 results; "
        "never recalculate or change eligibility, ranking, capacity, shifts, or nurse assignment. "
        "Use exact candidate names and only recorded reasons. When at least two candidates are ranked, compare the first "
        "two by name and recorded reasons. Never generate, estimate, restate, or modify numeric H6 scores; the UI renders "
        "the exact scores in a separate backend-generated deterministic evidence table. "
        "H6 has no tools here: do not assign, approve, reject, or write. "
        "Use concise Markdown with a direct answer, useful headings and bullets. Include decision considerations, evidence "
        "limitations, and a next action only when relevant. "
        "If no ranked candidates exist, say no eligible recommendation is present; never invent one. Do not invent "
        "missing values; state when a field is not recorded. For general questions, answer naturally "
        "without forcing the candidate template. Human approval remains required for every assignment change.\n"
        "H6 evidence JSON: " + evidence_json
    )
    provider_started = time.perf_counter()
    try:
        answer, _ = generate_with_tools(
            use_vertexai=settings.google_genai_use_vertexai,
            api_key=provider_api_key(settings),
            project=settings.google_cloud_project.strip(),
            location=settings.google_cloud_location.strip(),
            model=settings.gemini_model.strip(),
            system_instruction=instruction,
            messages=messages,
            tools=[],
            tool_executor=lambda *_: (_ for _ in ()).throw(RuntimeError("H6 explanations have no tools")),
            request_timeout_ms=30_000,
            max_transient_retries=0,
            max_output_tokens=800,
            diagnostic_request_id=request_id,
        )
    except GeminiRateLimited as exc:
        provider_ms = (time.perf_counter() - provider_started) * 1000
        backend_ms = (time.perf_counter() - route_started) * 1000
        response.headers["Server-Timing"] = (
            f"h6_evidence;dur={evidence_ms:.1f}, gemini;dur={provider_ms:.1f}, backend;dur={backend_ms:.1f}"
        )
        if exc.retry_after_seconds is not None and exc.retry_after_seconds > 0:
            response.headers["Retry-After"] = str(max(1, math.ceil(exc.retry_after_seconds)))
        log_stage(diagnostic_log, request_id, "request_entry", "end",
                  started_at=route_started, http_status=429,
                  error_category="rate_limit", error_code="http_429")
        raise HTTPException(status_code=429, detail={"error": str(exc)}) from None
    except GeminiTimedOut as exc:
        provider_ms = (time.perf_counter() - provider_started) * 1000
        backend_ms = (time.perf_counter() - route_started) * 1000
        response.headers["Server-Timing"] = (
            f"h6_evidence;dur={evidence_ms:.1f}, gemini;dur={provider_ms:.1f}, backend;dur={backend_ms:.1f}"
        )
        log_stage(diagnostic_log, request_id, "request_entry", "end",
                  started_at=route_started, http_status=504,
                  error_category="timeout", error_code="provider_timeout")
        raise HTTPException(status_code=504, detail={"error": str(exc)}) from None
    except GeminiProviderError as exc:
        provider_ms = (time.perf_counter() - provider_started) * 1000
        backend_ms = (time.perf_counter() - route_started) * 1000
        response.headers["Server-Timing"] = (
            f"h6_evidence;dur={evidence_ms:.1f}, gemini;dur={provider_ms:.1f}, backend;dur={backend_ms:.1f}"
        )
        _, category, code = safe_error_fields(exc)
        log_stage(diagnostic_log, request_id, "request_entry", "end",
                  started_at=route_started, http_status=503,
                  error_category=category, error_code=code)
        raise HTTPException(status_code=503, detail={"error": str(exc)}) from None
    except Exception as exc:
        provider_ms = (time.perf_counter() - provider_started) * 1000
        backend_ms = (time.perf_counter() - route_started) * 1000
        response.headers["Server-Timing"] = (
            f"h6_evidence;dur={evidence_ms:.1f}, gemini;dur={provider_ms:.1f}, backend;dur={backend_ms:.1f}"
        )
        _, category, code = safe_error_fields(exc)
        log_stage(diagnostic_log, request_id, "request_entry", "end",
                  started_at=route_started, http_status=500,
                  error_category=category, error_code=code)
        raise
    provider_ms = (time.perf_counter() - provider_started) * 1000
    backend_ms = (time.perf_counter() - route_started) * 1000
    response.headers["Server-Timing"] = (
        f"h6_evidence;dur={evidence_ms:.1f}, gemini;dur={provider_ms:.1f}, backend;dur={backend_ms:.1f}"
    )
    mode = "vertex_explanation" if settings.google_genai_use_vertexai else "gemini_developer_explanation"
    payload = {"answer": answer, "patient_id": body.patient_id.strip(), "specialty": body.specialty.strip(),
               "ranking_refreshed": True, "mode": mode,
               "deterministic_evidence": _deterministic_explanation_evidence(ranking["ranked_candidates"])}
    serialization_started = time.perf_counter()
    log_stage(diagnostic_log, request_id, "final_response_serialization", "start")
    response.background = BackgroundTask(
        _finish_h6_success_response, request_id, route_started, serialization_started,
    )
    return payload


@router.post("/recommendations/{patient_id}/reject")
def reject_recommendation(patient_id: str, request: Request, body: dict[str, Any] = Body(...)):
    actor = _require_head_nurse(request)
    nurse_id = str(body.get("nurse_id", "")).strip()
    specialty = str(body.get("specialty", "")).strip()
    reason = str(body.get("reason", "")).strip()[:1000]
    if not nurse_id or not specialty:
        raise HTTPException(status_code=400, detail={"error": "nurse_id and specialty are required"})
    pool = get_db_pool()
    with pool.connection() as conn:
        with conn.transaction():
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute("SELECT hospital_id FROM public.patients WHERE patient_id=%s FOR UPDATE", (patient_id,))
                patient = cur.fetchone()
                if not patient:
                    raise HTTPException(status_code=404, detail={"error": "Patient not found"})
                cur.execute("SELECT * FROM public.nurses WHERE nurse_id=%s", (nurse_id,))
                nurse = cur.fetchone()
                if not nurse:
                    raise HTTPException(status_code=404, detail={"error": "Nurse not found"})
                if str(nurse.get("specialty") or "").strip().casefold() != specialty.casefold():
                    raise HTTPException(status_code=409, detail={"error": "Recommendation specialty no longer matches"})
                if nurse.get("hospital_id") != patient["hospital_id"]:
                    raise HTTPException(status_code=409, detail={"error": "Nurse is at a different hospital"})
                _audit(cur, actor, "h6_recommendation", patient_id, "H6_RECOMMENDATION_REJECTED", {}, {"nurse_id": nurse_id, "reason": reason})
    return {"status": "rejected", "patient_id": patient_id, "nurse_id": nurse_id, "actor": actor_label(actor)}


def apply_approval(cur, actor: dict[str, Any], patient_id: str, nurse_id: str, specialty: str) -> dict[str, Any]:
    """Re-validate and apply one H6 assignment inside the caller's transaction."""
    if actor.get("role") != "Head Nurse" or actor.get("employeeId") != "NUR0001":
        raise HTTPException(status_code=403, detail={"error": "Only the authenticated Head Nurse can approve an assignment"})
    cur.execute("SELECT * FROM public.patients WHERE patient_id=%s FOR UPDATE", (patient_id,))
    patient = cur.fetchone()
    if not patient:
        raise HTTPException(status_code=404, detail={"error": "Patient not found"})
    cur.execute("SELECT nurse_id FROM public.nurses WHERE nurse_id=%s", (nurse_id,))
    if not cur.fetchone():
        raise HTTPException(status_code=404, detail={"error": "Nurse not found"})
    cur.execute("""
        SELECT * FROM public.nurse_patient_assignment
        WHERE patient_id=%s AND active_status=TRUE ORDER BY start_datetime_utc DESC
        FOR UPDATE
    """, (patient_id,))
    active = cur.fetchall()
    if len(active) != 1:
        raise HTTPException(status_code=409, detail={"error": "Expected exactly one active assignment; no changes were made"})
    prior = active[0]
    if prior["nurse_id"] == nurse_id:
        raise HTTPException(status_code=409, detail={"error": "Selected nurse is already assigned to this patient"})
    if patient["assigned_nurse_id"] != prior["nurse_id"]:
        raise HTTPException(status_code=409, detail={"error": "Patient and active assignment records disagree; no changes were made"})
    # Lock both nurse rows in ID order to serialize capacity checks
    # without introducing cross-assignment lock-order deadlocks.
    cur.execute("""
        SELECT * FROM public.nurses
        WHERE nurse_id=ANY(%s) ORDER BY nurse_id FOR UPDATE
    """, ([nurse_id, prior["nurse_id"]],))
    nurse_rows = {row["nurse_id"]: row for row in cur.fetchall()}
    selected_nurse = nurse_rows.get(nurse_id)
    previous_nurse = nurse_rows.get(prior["nurse_id"])
    if not selected_nurse or not previous_nurse:
        raise HTTPException(status_code=409, detail={"error": "An assignment nurse record is missing; no changes were made"})
    # The patient row lock serializes replacements for this patient.
    latest = _recommendations(cur, patient_id, specialty)
    candidate = next((c for c in latest["ranked_candidates"] if c["nurse_id"] == nurse_id), None)
    if not candidate:
        raise HTTPException(status_code=409, detail={"error": "Selected nurse is no longer an eligible H6 recommendation", "excluded_candidates": latest["excluded_candidates"]})
    cur.execute("SELECT COUNT(*) AS n FROM public.nurse_patient_assignment WHERE nurse_id=%s AND active_status=TRUE", (nurse_id,))
    active_count = int(cur.fetchone()["n"])
    current_load = max(int(selected_nurse.get("current_patient_load") or 0), active_count)
    capacity = int(selected_nurse.get("patient_assignment_capacity") or 0)
    if str(selected_nurse.get("employment_status") or "").strip().casefold() != "active":
        raise HTTPException(status_code=409, detail={"error": "Selected nurse is unavailable"})
    if selected_nurse["hospital_id"] != patient["hospital_id"]:
        raise HTTPException(status_code=409, detail={"error": "Selected nurse is at a different hospital"})
    if current_load >= capacity:
        raise HTTPException(status_code=409, detail={"error": "Selected nurse reached assignment capacity"})
    if str(selected_nurse.get("specialty") or "").strip().casefold() != specialty.casefold():
        raise HTTPException(status_code=409, detail={"error": "Selected nurse specialty no longer matches"})
    before_patient = {"assigned_nurse_id": patient["assigned_nurse_id"]}
    now_assignment_id = f"H6-{int(time.time()*1000)}-{secrets.token_hex(4).upper()}"
    cur.execute("UPDATE public.nurse_patient_assignment SET active_status=FALSE WHERE assignment_id=%s AND active_status=TRUE RETURNING *", (prior["assignment_id"],))
    ended = cur.fetchone()
    if not ended:
        raise HTTPException(status_code=409, detail={"error": "Active assignment changed; no assignment was saved"})
    cur.execute("""
        INSERT INTO public.nurse_patient_assignment
          (assignment_id,nurse_id,patient_id,hospital_id,care_role,start_datetime_utc,visit_frequency,active_status,scenario_id)
        VALUES (%s,%s,%s,%s,%s,NOW(),%s,TRUE,%s) RETURNING *
    """, (now_assignment_id,nurse_id,patient_id,patient["hospital_id"],prior["care_role"],prior["visit_frequency"],H6_SCENARIO))
    inserted = cur.fetchone()
    cur.execute("UPDATE public.patients SET assigned_nurse_id=%s WHERE patient_id=%s RETURNING assigned_nurse_id", (nurse_id,patient_id))
    updated_patient = cur.fetchone()
    cur.execute("UPDATE public.nurses SET current_patient_load=GREATEST(0,current_patient_load-1) WHERE nurse_id=%s", (prior["nurse_id"],))
    cur.execute("UPDATE public.nurses SET current_patient_load=current_patient_load+1 WHERE nurse_id=%s RETURNING current_patient_load", (nurse_id,))
    new_load = cur.fetchone()["current_patient_load"]
    _audit(cur, actor, "nurse_patient_assignment", prior["assignment_id"], "H6_ASSIGNMENT_SUPERSEDED", prior, ended)
    _audit(cur, actor, "nurse_patient_assignment", now_assignment_id, "H6_ASSIGNMENT_APPROVED", {}, inserted)
    _audit(cur, actor, "patients", patient_id, "H6_NURSE_ASSIGNMENT_APPROVED", before_patient, updated_patient)
    _audit(cur, actor, "nurses", nurse_id, "H6_WORKLOAD_INCREMENTED", {"current_patient_load": selected_nurse["current_patient_load"]}, {"current_patient_load": new_load})
    if prior["nurse_id"] != nurse_id:
        cur.execute("SELECT current_patient_load FROM public.nurses WHERE nurse_id=%s", (prior["nurse_id"],))
        previous_load = cur.fetchone()["current_patient_load"]
        _audit(cur, actor, "nurses", prior["nurse_id"], "H6_WORKLOAD_DECREMENTED", {"current_patient_load": previous_nurse["current_patient_load"]}, {"current_patient_load": previous_load})
    return {"status": "approved", "patient_id": patient_id, "assignment_id": now_assignment_id,
            "previous_nurse_id": prior["nurse_id"], "nurse_id": nurse_id,
            "current_patient_load": new_load, "message": f"{actor.get('name') or 'The Head Nurse'} approved the assignment; assignment history and audit records were saved."}


@router.post("/recommendations/{patient_id}/approve")
def approve_recommendation(patient_id: str, request: Request, body: dict[str, Any] = Body(...)):
    actor = _require_head_nurse(request)
    nurse_id = str(body.get("nurse_id", "")).strip()
    specialty = str(body.get("specialty", "")).strip()
    if not nurse_id or not specialty:
        raise HTTPException(status_code=400, detail={"error": "nurse_id and specialty are required"})
    pool = get_db_pool()
    try:
        with pool.connection() as conn:
            with conn.transaction():
                with conn.cursor(row_factory=dict_row) as cur:
                    result = apply_approval(cur, actor, patient_id, nurse_id, specialty)
        return result
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail={"error": "Assignment transaction failed; no assignment was committed"}) from exc
