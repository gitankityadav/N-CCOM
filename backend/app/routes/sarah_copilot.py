"""Conversational, role-scoped Care Compass Copilot and read-only agent tools."""
from __future__ import annotations

import json
import logging
import re
import urllib.error
import urllib.request
from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from psycopg.rows import dict_row

from app.auth import get_actor
from app.config import get_settings
from app.copilot_context import model_context_for_tool, validate_registered_tool_call
from app.copilot_conversations import (
    MAX_USER_MESSAGE_CHARS,
    authenticated_owner,
    load_conversation,
    new_conversation_id,
    save_exchange,
)
from app.database import get_db_pool

router = APIRouter(prefix="/api/sarah/copilot", tags=["Care Compass Copilot"])
log = logging.getLogger("care_compass.copilot")


class ChatBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    message: str = Field(min_length=1, max_length=MAX_USER_MESSAGE_CHARS)
    conversation_id: UUID | None = None


# Categories are deliberate allowlists; no user or model supplied SQL is run.
ROLE_DATASETS = {
    "Head Nurse": {"nursing_workforce", "patient_alerts", "patients", "facilities", "therapy", "devices", "device_alarms", "maintenance", "logistics", "shipment_events", "distribution_centers", "suppliers", "inventory", "resilience"},
    "Nurse": {"my_care", "patient_alerts", "facilities", "therapy", "devices", "device_alarms"},
    "Logistics Manager": {"facilities", "logistics", "shipment_events", "distribution_centers", "suppliers", "inventory", "resilience"},
    "Technician": {"facilities", "devices", "device_alarms", "maintenance", "resilience"},
    "Doctor": {"patients", "patient_alerts", "facilities", "therapy", "devices", "device_alarms", "resilience"},
    "Administrator": {"nursing_workforce", "patient_alerts", "patients", "facilities", "therapy", "devices", "device_alarms", "maintenance", "logistics", "shipment_events", "distribution_centers", "suppliers", "inventory", "resilience"},
    "Auditor": {"nursing_workforce", "patient_alerts", "patients", "facilities", "therapy", "devices", "device_alarms", "maintenance", "logistics", "shipment_events", "distribution_centers", "suppliers", "inventory", "resilience"},
    "Clinical Dispatcher": {"nursing_workforce", "patient_alerts", "patients", "facilities", "therapy", "devices", "device_alarms", "maintenance", "logistics", "shipment_events", "distribution_centers", "suppliers", "inventory", "resilience"},
}
LABELS = {
    "nursing_workforce": "nurse workforce and assignment load", "patient_alerts": "open patient risks",
    "patients": "patient records", "my_care": "patients in your assigned care scope",
    "facilities": "hospital records", "therapy": "open therapy sessions", "devices": "medical devices",
    "device_alarms": "device alarm records", "shipment_events": "shipment event records",
    "distribution_centers": "distribution center records", "suppliers": "supplier records",
    "maintenance": "open maintenance tickets and work orders", "logistics": "shipment records",
    "inventory": "inventory and reorder records", "resilience": "open resilience alerts",
}
SARAH_WORKSPACE_LABELS = {
    "PATIENT_CARE": "active patient overview",
    "CLINICAL_ALERT": "clinical alerts",
    "CARE_PLANNING": "care planning overview",
    "HANDOVER": "shift handover summary",
    "OPERATIONS_COPILOT": "operations summary",
}


def _is_sarah(actor: dict[str, Any]) -> bool:
    return actor.get("role") == "Head Nurse" and actor.get("employeeId") == "NUR0001"


def _dataset_rows(dataset: str, search: str, actor: dict[str, Any]) -> list[dict[str, Any]]:
    if dataset not in ROLE_DATASETS.get(actor.get("role"), set()):
        raise HTTPException(status_code=403, detail={"error": f"Your role is not authorised to access {LABELS.get(dataset, 'that dataset')}."})
    term = search.strip()[:120]
    pattern = f"%{term}%"
    role, nurse_id = actor.get("role"), actor.get("nurseId") or ""
    with get_db_pool().connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        if dataset == "nursing_workforce":
            cur.execute("""
                WITH assignment_load AS (
                  SELECT nurse_id,COUNT(DISTINCT patient_id)::int AS active_assignment_count
                  FROM public.nurse_patient_assignment WHERE active_status=TRUE GROUP BY nurse_id
                )
                SELECT n.nurse_id,n.full_name,n.specialty,n.shift,n.employment_status,
                  n.patient_assignment_capacity,n.current_patient_load,COALESCE(a.active_assignment_count,0) AS active_assignment_count,
                  h.hospital_name
                FROM public.nurses n LEFT JOIN assignment_load a ON a.nurse_id=n.nurse_id
                LEFT JOIN public.hospitals h ON h.hospital_id=n.hospital_id
                WHERE (%s='' OR n.full_name ILIKE %s OR COALESCE(n.specialty,'') ILIKE %s
                  OR COALESCE(h.hospital_name,'') ILIKE %s OR COALESCE(n.employment_status,'') ILIKE %s)
                ORDER BY n.full_name LIMIT 150
            """, (term, pattern, pattern, pattern, pattern))
        elif dataset in {"patient_alerts", "patients", "my_care"}:
            if dataset == "patient_alerts":
                cur.execute("""
                  SELECT r.risk_id,r.patient_id,p.first_name,p.last_name,r.risk_type,r.severity,r.status,
                    p.hospital_id,h.hospital_name,p.acuity_level
                  FROM public.risk_register r JOIN public.patients p ON p.patient_id=r.patient_id
                  LEFT JOIN public.hospitals h ON h.hospital_id=p.hospital_id
                  WHERE LOWER(COALESCE(r.status,'')) NOT IN ('resolved','closed','inactive')
                    AND (%s<>'Nurse' OR p.assigned_nurse_id=%s OR EXISTS(SELECT 1 FROM public.nurse_patient_assignment a
                      WHERE a.patient_id=p.patient_id AND a.nurse_id=%s AND a.active_status=TRUE))
                    AND (%s='' OR p.patient_id ILIKE %s OR p.first_name ILIKE %s OR p.last_name ILIKE %s
                      OR COALESCE(h.hospital_name,'') ILIKE %s OR r.risk_type ILIKE %s)
                  ORDER BY CASE UPPER(COALESCE(r.severity,'')) WHEN 'CRITICAL' THEN 0 WHEN 'HIGH' THEN 1 ELSE 2 END,
                    p.patient_id LIMIT 150
                """, (role, nurse_id, nurse_id, term, pattern, pattern, pattern, pattern, pattern))
            else:
                scope = role == "Nurse"
                cur.execute("""
                  SELECT p.patient_id,p.first_name,p.last_name,p.primary_condition,p.acuity_level,p.risk_score,
                    p.discharge_status,p.hospital_id,h.hospital_name,n.full_name AS assigned_nurse
                  FROM public.patients p LEFT JOIN public.hospitals h ON h.hospital_id=p.hospital_id
                  LEFT JOIN public.nurses n ON n.nurse_id=p.assigned_nurse_id
                  WHERE (NOT %s OR p.assigned_nurse_id=%s OR EXISTS(SELECT 1 FROM public.nurse_patient_assignment a
                    WHERE a.patient_id=p.patient_id AND a.nurse_id=%s AND a.active_status=TRUE))
                    AND (%s='' OR p.patient_id ILIKE %s OR p.first_name ILIKE %s OR p.last_name ILIKE %s OR COALESCE(h.hospital_name,'') ILIKE %s)
                  ORDER BY p.patient_id LIMIT 150
                """, (scope, nurse_id, nurse_id, term, pattern, pattern, pattern, pattern))
        elif dataset == "facilities":
            cur.execute("""
              SELECT hospital_id,hospital_name,city,state,
                to_jsonb(h)->>'total_beds' AS total_beds,to_jsonb(h)->>'icu_beds' AS icu_beds,
                to_jsonb(h)->>'icu_occupied_beds' AS icu_occupied_beds,
                to_jsonb(h)->>'operational_status' AS operational_status
              FROM public.hospitals h
              WHERE (%s='' OR hospital_name ILIKE %s OR COALESCE(city,'') ILIKE %s OR COALESCE(state,'') ILIKE %s)
              ORDER BY hospital_name LIMIT 80
            """, (term, pattern, pattern, pattern))
        elif dataset == "therapy":
            cur.execute("""
              SELECT t.session_id,t.patient_id,p.first_name,p.last_name,t.scheduled_datetime_utc,t.session_status,
                p.hospital_id,h.hospital_name
              FROM public.therapy_sessions t JOIN public.patients p ON p.patient_id=t.patient_id
              LEFT JOIN public.hospitals h ON h.hospital_id=p.hospital_id
              WHERE LOWER(COALESCE(t.session_status,'')) NOT IN ('completed','cancelled','canceled')
                AND (%s<>'Nurse' OR p.assigned_nurse_id=%s OR EXISTS(SELECT 1 FROM public.nurse_patient_assignment a
                  WHERE a.patient_id=p.patient_id AND a.nurse_id=%s AND a.active_status=TRUE))
                AND (%s='' OR p.patient_id ILIKE %s OR p.first_name ILIKE %s OR p.last_name ILIKE %s
                  OR COALESCE(h.hospital_name,'') ILIKE %s OR t.session_status ILIKE %s)
              ORDER BY t.scheduled_datetime_utc NULLS LAST LIMIT 150
            """, (role, nurse_id, nurse_id, term, pattern, pattern, pattern, pattern, pattern))
        elif dataset == "devices":
            cur.execute("""
              SELECT d.device_id,d.manufacturer,d.model,d.device_type,d.operational_status,d.hospital_id,
                d.location_unit,d.health_score,h.hospital_name
              FROM public.medical_devices d LEFT JOIN public.hospitals h ON h.hospital_id=d.hospital_id
              WHERE (%s='' OR d.device_id ILIKE %s OR COALESCE(d.device_type,'') ILIKE %s
                OR COALESCE(d.operational_status,'') ILIKE %s OR COALESCE(h.hospital_name,'') ILIKE %s)
              ORDER BY d.device_id LIMIT 150
            """, (term, pattern, pattern, pattern, pattern))
        elif dataset == "device_alarms":
            cur.execute("""
              SELECT a.alarm_id,a.device_id,a.hospital_id,a.triggered_datetime_utc,a.alarm_type,a.severity,a.status,a.ticket_id,
                d.device_type,d.operational_status,h.hospital_name
              FROM public.device_alarms a LEFT JOIN public.medical_devices d ON d.device_id=a.device_id
              LEFT JOIN public.hospitals h ON h.hospital_id=a.hospital_id
              WHERE LOWER(COALESCE(a.status,'')) NOT IN ('resolved','closed','cleared','complete','completed')
                AND (%s='' OR a.alarm_id ILIKE %s OR COALESCE(a.device_id,'') ILIKE %s
                  OR COALESCE(a.alarm_type,'') ILIKE %s OR COALESCE(a.severity,'') ILIKE %s
                  OR COALESCE(h.hospital_name,'') ILIKE %s)
              ORDER BY CASE UPPER(COALESCE(a.severity,'')) WHEN 'CRITICAL' THEN 0 WHEN 'HIGH' THEN 1 ELSE 2 END,
                a.triggered_datetime_utc DESC LIMIT 150
            """, (term, pattern, pattern, pattern, pattern, pattern))
        elif dataset == "maintenance":
            cur.execute("""
              SELECT 'service_ticket' AS record_type,t.ticket_id AS record_id,t.device_id,t.status,
                t.assigned_technician_id,NULL::text AS outcome
              FROM public.service_tickets t
              WHERE LOWER(COALESCE(t.status,'')) NOT IN ('closed','resolved','complete','completed','cancelled','canceled')
                AND (%s='' OR t.ticket_id ILIKE %s OR COALESCE(t.device_id,'') ILIKE %s OR t.status ILIKE %s)
              UNION ALL
              SELECT 'work_order',w.work_order_id,w.device_id,w.status,NULL::text,w.outcome
              FROM public.work_orders w
              WHERE LOWER(COALESCE(w.status,'')) NOT IN ('closed','resolved','complete','completed','cancelled','canceled')
                AND (%s='' OR w.work_order_id ILIKE %s OR COALESCE(w.device_id,'') ILIKE %s OR w.status ILIKE %s)
              LIMIT 150
            """, (term, pattern, pattern, pattern, term, pattern, pattern, pattern))
        elif dataset == "logistics":
            cur.execute("""
              SELECT shipment_id,shipment_status,priority,estimated_delivery_utc,destination_city,destination_state,
                destination_hospital_id,distribution_center_id,supply_category,item_description
              FROM public.logistics_shipments
              WHERE (%s='' OR shipment_id ILIKE %s OR COALESCE(shipment_status,'') ILIKE %s
                OR COALESCE(priority,'') ILIKE %s OR COALESCE(destination_city,'') ILIKE %s
                OR COALESCE(destination_state,'') ILIKE %s OR COALESCE(item_description,'') ILIKE %s)
              ORDER BY CASE WHEN LOWER(COALESCE(shipment_status,'')) LIKE 'delay%%' THEN 0 ELSE 1 END,
                estimated_delivery_utc NULLS LAST LIMIT 150
            """, (term, pattern, pattern, pattern, pattern, pattern, pattern))
        elif dataset == "shipment_events":
            cur.execute("""
              SELECT e.shipment_event_id,e.shipment_id,e.event_status,e.event_datetime_utc,e.recorded_by,
                s.shipment_status,s.priority,s.destination_city,s.destination_state,s.destination_hospital_id
              FROM public.shipment_events e LEFT JOIN public.logistics_shipments s ON s.shipment_id=e.shipment_id
              WHERE (%s='' OR e.shipment_id ILIKE %s OR e.event_status ILIKE %s
                OR COALESCE(s.destination_city,'') ILIKE %s OR COALESCE(s.destination_hospital_id,'') ILIKE %s)
              ORDER BY e.event_datetime_utc DESC LIMIT 150
            """, (term, pattern, pattern, pattern, pattern))
        elif dataset == "distribution_centers":
            cur.execute("""
              SELECT distribution_center_id,name,city,state,operational_status
              FROM public.distribution_centers
              WHERE (%s='' OR distribution_center_id ILIKE %s OR name ILIKE %s OR COALESCE(city,'') ILIKE %s
                OR COALESCE(state,'') ILIKE %s OR COALESCE(operational_status,'') ILIKE %s)
              ORDER BY name LIMIT 100
            """, (term, pattern, pattern, pattern, pattern, pattern))
        elif dataset == "suppliers":
            cur.execute("""
              SELECT supplier_id,supplier_name,supplier_category,status FROM public.suppliers
              WHERE (%s='' OR supplier_id ILIKE %s OR supplier_name ILIKE %s
                OR COALESCE(supplier_category,'') ILIKE %s OR COALESCE(status,'') ILIKE %s)
              ORDER BY supplier_name LIMIT 100
            """, (term, pattern, pattern, pattern, pattern))
        elif dataset == "inventory":
            cur.execute("""
              SELECT inventory_id,item_name,distribution_center_id,on_hand_qty,reserved_qty,available_qty,reorder_threshold
              FROM public.inventory WHERE (%s='' OR item_name ILIKE %s OR distribution_center_id ILIKE %s)
              ORDER BY CASE WHEN available_qty<=reorder_threshold THEN 0 ELSE 1 END,available_qty ASC LIMIT 150
            """, (term, pattern, pattern))
        elif dataset == "resilience":
            cur.execute("""
              SELECT alert_id,alert_type,severity,alert_status,title,description,affected_city,affected_state,hospital_id,response_action
              FROM public.resilience_alerts
              WHERE LOWER(COALESCE(alert_status,'')) NOT IN ('resolved','closed','inactive')
                AND (%s='' OR title ILIKE %s OR COALESCE(affected_city,'') ILIKE %s
                  OR COALESCE(hospital_id,'') ILIKE %s OR COALESCE(alert_type,'') ILIKE %s)
              ORDER BY CASE UPPER(COALESCE(severity,'')) WHEN 'CRITICAL' THEN 0 WHEN 'HIGH' THEN 1 ELSE 2 END LIMIT 150
            """, (term, pattern, pattern, pattern, pattern))
        else:
            raise HTTPException(status_code=400, detail={"error": "Unknown Care Compass dataset."})
        return cur.fetchall()


def _is_head_nurse(actor: dict[str, Any]) -> bool:
    return _is_sarah(actor)


def _available_tools(actor: dict[str, Any], *, include_agent_workspaces: bool = True) -> list[dict[str, Any]]:
    datasets = sorted(ROLE_DATASETS.get(actor.get("role"), set()))
    tools = [{"type": "function", "function": {"name": "search_care_compass_data",
      "description": "Query a curated, role-authorised Care Compass PostgreSQL dataset read-only. Cite the records returned and note limits or empty results.",
      "parameters": {"type": "object", "properties": {"dataset": {"type": "string", "enum": datasets},
        "search": {"type": "string", "maxLength": 120, "description": "Optional patient, facility, nurse, status, or operational record filter."}},
        "required": ["dataset"], "additionalProperties": False}}}]
    if _is_head_nurse(actor):
        if include_agent_workspaces:
            tools.append(
          {"type": "function", "function": {"name": "invoke_existing_sarah_agent",
            "description": "Run an existing Sarah read-only agent workspace against PostgreSQL. This does not perform actions.",
            "parameters": {"type": "object", "properties": {"agent_code": {"type": "string", "enum": ["PATIENT_CARE", "CLINICAL_ALERT", "CARE_PLANNING", "HANDOVER", "OPERATIONS_COPILOT"]}}, "required": ["agent_code"], "additionalProperties": False}}},
            )
        tools.append({"type": "function", "function": {"name": "get_h6_nurse_recommendations",
            "description": "Read H6's ranked nurse recommendations. This is not assignment approval. The nurse specialty must be explicitly chosen by Emily; never infer it from patient condition.",
            "parameters": {"type": "object", "properties": {"patient_id": {"type": "string", "maxLength": 80}, "specialty": {"type": "string", "maxLength": 100}}, "required": ["patient_id", "specialty"], "additionalProperties": False}}})
    return tools


def _call_tool(name: str, args: dict[str, Any], actor: dict[str, Any], request: Request,
               user_messages: list[str]) -> tuple[dict[str, Any], str]:
    if name == "search_care_compass_data":
        dataset = str(args.get("dataset", ""))
        records = _dataset_rows(dataset, str(args.get("search", "")), actor)
        return {"source": "Care Compass records", "dataset": dataset, "returned": len(records), "records": records}, f"Care Compass records: {LABELS.get(dataset, 'live data')}"
    if name == "invoke_existing_sarah_agent":
        if not _is_head_nurse(actor):
            raise HTTPException(status_code=403, detail={"error": "Sarah's agent workspaces are restricted to Emily Carter, Head Nurse."})
        from app.routes.sarah_agents import get_agent_workspace
        code = str(args.get("agent_code", "")).upper()
        result = get_agent_workspace(code, request)
        return result, f"Care Compass: {SARAH_WORKSPACE_LABELS.get(code, 'read-only overview')}"
    if name == "get_h6_nurse_recommendations":
        if not _is_head_nurse(actor):
            raise HTTPException(status_code=403, detail={"error": "H6 recommendations are restricted to Emily Carter, Head Nurse."})
        patient_id, specialty = str(args.get("patient_id", "")).strip()[:80], str(args.get("specialty", "")).strip()[:100]
        if not patient_id or not specialty or not any(specialty.casefold() in message.casefold() for message in user_messages):
            return {"needs_user_input": "Ask Emily to choose a recorded nurse specialty explicitly. No specialty was inferred and H6 was not run."}, "H6: awaiting user-selected specialty"
        from app.routes.h6_agent import _recommendations
        with get_db_pool().connection() as conn, conn.cursor(row_factory=dict_row) as cur:
            result = _recommendations(cur, patient_id, specialty)
        evidence = {key: result[key] for key in ("requested_specialty", "ranked_candidates", "excluded_candidates", "patient_context", "limitations")}
        return {"agent": "H6 Nurse Assignment Agent", "mode": "read_only_recommendation", **evidence}, "Nurse recommendations"
    raise HTTPException(status_code=400, detail={"error": "The requested Copilot tool is not available."})


def _provider_request(api_key: str, model: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]:
    payload = json.dumps({"model": model, "messages": messages, "tools": tools, "tool_choice": "auto",
                          "temperature": 0.2, "max_tokens": 1200}).encode("utf-8")
    req = urllib.request.Request("https://api.openai.com/v1/chat/completions", data=payload,
        headers={"Authorization": "Bearer " + api_key, "Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            if "application/json" not in (response.headers.get("Content-Type", "").lower()):
                raise HTTPException(status_code=502, detail={"error": "The configured model provider returned a non-JSON response."})
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        log.warning("Copilot provider returned HTTP %s", exc.code)
        raise HTTPException(status_code=502, detail={"error": f"The configured model provider returned HTTP {exc.code}. Check the backend model configuration."}) from None
    except (TimeoutError, urllib.error.URLError):
        raise HTTPException(status_code=504, detail={"error": "The model provider timed out. No fallback response was fabricated."}) from None
    except (json.JSONDecodeError, KeyError, TypeError):
        raise HTTPException(status_code=502, detail={"error": "The configured model provider returned an invalid response."}) from None


def _system_prompt(actor: dict[str, Any], *, vertex_only: bool = False) -> str:
    datasets = ", ".join(sorted(ROLE_DATASETS.get(actor.get("role"), set())))
    if not _is_head_nurse(actor):
        agent_scope = "Sarah's H6 ranking is not available to this account."
    elif vertex_only:
        agent_scope = "This Emily Carter session may retrieve read-only Care Compass records and H6 rankings only; do not invoke other Sarah agents."
    else:
        agent_scope = "This Emily Carter session may invoke Sarah's read-only agents and H6 ranking."
    return ("You are the Care Compass conversational operations assistant. Speak naturally, use the recent conversation to resolve follow-ups, and ask a short clarifying question when a person or request is ambiguous. "
      "Answer general workflow questions from the conversation without unnecessary tool calls. For current Care Compass facts, use only the tools supplied in this request. "
      "Never invent records, statuses, staffing, citations, policies, clinical values, or tool results. Distinguish recorded facts from recommendations, state what evidence supports an answer, and disclose missing or limited data. "
      "Do not repeat patient details that are not needed to answer the request, and do not reveal internal tool or database implementation details. "
      "All tools are read-only: never approve, assign, update, or claim an operational action was completed. For H6, require an explicitly user-selected recorded specialty; do not infer one from diagnosis. "
      "For follow-up questions about H6 candidates or exclusions, call H6 again to retrieve a fresh deterministic ranking before explaining or comparing candidates. "
      "Do not diagnose, prescribe, or recommend medication changes. For urgent deterioration, direct the user to local emergency protocols and qualified clinicians. Use concise Markdown. "
      f"Authenticated persona: {actor.get('role')}. Available data categories: {datasets}. {agent_scope}")


def _offline_live_answer(question: str, history: list[dict[str, str]], actor: dict[str, Any], request: Request) -> tuple[str, list[dict[str, Any]], list[str]]:
    """Local, deterministic SQL path used when no model key exists; never invents answers."""
    user_texts = [m["content"] for m in history if m["role"] == "user"][-5:]
    combined = " ".join(user_texts).lower()
    q = question.lower()
    allowed = ROLE_DATASETS.get(actor.get("role"), set())
    search = ""
    facility = re.search(r"\b(?:at|in|for|about)\s+(?:those\s+(?:working\s+)?(?:at|in)\s+)?([A-Z][A-Za-z .'-]{2,45})", question)
    if facility: search = facility.group(1).strip(" .?")
    evidence, invoked = [], []

    if any(w in combined for w in ("alternative nurse", "recommend a nurse", "h6 recommendation", "h6 ranking")):
        if not _is_head_nurse(actor):
            return "H6 recommendations are restricted to Emily Carter, the authorised Head Nurse. No agent was invoked.", evidence, invoked
        # Require a digit after PAT so the natural-language word "patient" is
        # never mistaken for an identifier (PATIENT also matches PAT[A-Z]+).
        patient = re.search(r"\bPAT[0-9][0-9A-Z-]*\b", " ".join(user_texts), re.I)
        if not patient:
            return "Please provide a patient ID and choose a nurse specialty exactly as recorded. I will not infer a specialty or change an assignment.", evidence, invoked
        rows = _dataset_rows("nursing_workforce", "", actor)
        specialties = {str(r.get("specialty") or "").strip() for r in rows if r.get("specialty")}
        specialty = next((s for s in specialties if any(s.casefold() in m.casefold() for m in user_texts)), None)
        if not specialty:
            return "Please explicitly choose one of the specialties recorded for nurses before I query H6. No specialty was inferred.", evidence, invoked
        from app.routes.h6_agent import _recommendations
        with get_db_pool().connection() as conn, conn.cursor(row_factory=dict_row) as cur:
            result = _recommendations(cur, patient.group(0), specialty)
        evidence.append({"source": "H6 Nurse Assignment Agent", **result}); invoked.append("Nurse recommendations")
        candidates = result.get("ranked_candidates", [])
        answer = f"I found {len(candidates)} eligible nurse candidate(s) for {result['patient']['name']} ({patient.group(0)}) matching the selected specialty {specialty}."
        if candidates:
            answer += "\n\n" + "\n".join(f"{i}. **{c['nurse_name']}** ({c['nurse_id']}) — score {c['score']}; {', '.join(c['reasons'])}." for i, c in enumerate(candidates[:5], 1))
        answer += "\n\nThis is a recommendation only. Assignment requires approval in the existing H6 workflow; no record was changed."
        return answer, evidence, invoked

    agent = next((code for needles, code in [
        (("handover agent", "prepare handover", "shift handover"), "HANDOVER"),
        (("patient care agent", "patient care workspace"), "PATIENT_CARE"),
        (("clinical alert agent", "alert agent"), "CLINICAL_ALERT"),
        (("care planning agent",), "CARE_PLANNING"),
        (("operations agent", "operations snapshot"), "OPERATIONS_COPILOT")
    ] if any(x in q for x in needles)), None)
    if agent:
        if not _is_head_nurse(actor):
            return "Sarah's existing read-only agent workspaces are restricted to Emily Carter, Head Nurse. No agent was invoked.", evidence, invoked
        from app.routes.sarah_agents import get_agent_workspace
        result = get_agent_workspace(agent, request)
        evidence.append({"source": f"Sarah agent {agent}", **result}); invoked.append(f"Care Compass: {SARAH_WORKSPACE_LABELS.get(agent, 'read-only overview')}")
        summary = result.get("summary", {})
        return (f"Here is the current {SARAH_WORKSPACE_LABELS.get(agent, 'read-only overview')}: " + ", ".join(f"{k.replace('_',' ')}: {v}" for k,v in summary.items()) + ". No operational action was performed.", evidence, invoked)

    dataset = None
    if any(w in q for w in ("nurse", "nurses", "staff", "workload", "overload", "capacity")):
        dataset = "nursing_workforce"
    elif any(w in q for w in ("alert", "risk", "critical", "intervention", "unresolved")): dataset = "patient_alerts"
    elif any(w in q for w in ("therapy", "session", "visit", "overdue")): dataset = "therapy"
    elif "shipment event" in q or "shipment history" in q: dataset = "shipment_events"
    elif any(w in q for w in ("distribution center", "distribution centre")): dataset = "distribution_centers"
    elif "supplier" in q: dataset = "suppliers"
    elif any(w in q for w in ("shipment", "logistic", "delivery", "disruption", "supply route")): dataset = "logistics"
    elif any(w in q for w in ("inventory", "stock", "reorder", "supplies")): dataset = "inventory"
    elif "alarm" in q: dataset = "device_alarms"
    elif "device" in q and "maintenance" in q: dataset = "devices"
    elif any(w in q for w in ("maintenance", "work order", "service ticket")): dataset = "maintenance"
    elif any(w in q for w in ("device", "alarm")): dataset = "devices"
    elif any(w in q for w in ("patient", "patients", "care record", "census")):
        dataset = "my_care" if actor.get("role") == "Nurse" else "patients"
    elif any(w in q for w in ("resilience", "weather alert", "operational alert")): dataset = "resilience"
    elif any(w in q for w in ("hospital", "facility", "columbus")): dataset = "facilities"
    if dataset is None and len(user_texts)>1 and any(w in q for w in ("what about", "and those", "them", "why", "explain")):
        previous = " ".join(user_texts[:-1]).lower()
        if any(w in previous for w in ("nurse", "staff", "workload")): dataset = "nursing_workforce"
        elif any(w in previous for w in ("alert", "risk", "critical")): dataset = "patient_alerts"
        elif any(w in previous for w in ("shipment", "logistic", "delivery")): dataset = "logistics"
        elif any(w in previous for w in ("device", "maintenance", "alarm")): dataset = "devices"
        elif any(w in previous for w in ("therapy", "session")): dataset = "therapy"
    if not dataset:
        return ("The model provider is not configured, so open-ended reasoning is unavailable. I can answer specific questions using authorised live data or invoke a read-only Sarah/H6 capability when permitted. No data was queried for this message.", evidence, invoked)
    if dataset not in allowed:
        return (f"Your {actor.get('role')} role is not authorised to access {LABELS[dataset]}. No query was run.", evidence, invoked)
    datasets = [dataset]
    if dataset == "facilities" and any(w in q for w in ("situation", "overview", "explain")):
        datasets.extend(x for x in ("patient_alerts", "logistics", "devices", "resilience") if x in allowed)
    for name in datasets:
        rows = _dataset_rows(name, search, actor)
        evidence.append({"source": "Care Compass PostgreSQL", "dataset": name, "returned": len(rows), "records": rows})
        invoked.append(f"Care Compass records: {LABELS.get(name, 'live data')}")
    rows = evidence[0]["records"]
    if dataset == "nursing_workforce":
        full = [(r,max(int(r.get("current_patient_load") or 0),int(r.get("active_assignment_count") or 0)),int(r.get("patient_assignment_capacity") or 0)) for r in rows]
        overloaded = [(r,load,cap) for r,load,cap in full if cap>0 and load>=cap]
        if any(w in q for w in ("overload", "capacity", "full")):
            body = "\n".join(f"- {r['full_name']} ({r['nurse_id']}) — {load}/{cap}; {r.get('employment_status') or 'status not recorded'}; {r.get('hospital_name') or 'facility not recorded'}." for r,load,cap in overloaded[:20]) or "No nurse in the returned records is at or above recorded capacity."
            answer = f"I found **{len(overloaded)}** nurses at or above recorded assignment capacity among {len(rows)} returned records.\n\n{body}"
        else:
            answer = f"I queried {len(rows)} live workforce records.\n\n" + "\n".join(f"- {r['full_name']} ({r['nurse_id']}) — {r.get('specialty') or 'specialty not recorded'}, {r.get('current_patient_load') or 0}/{r.get('patient_assignment_capacity') or 'capacity not recorded'}, {r.get('employment_status') or 'status not recorded'}." for r in rows[:20])
    elif dataset == "patient_alerts":
        filtered = [r for r in rows if str(r.get("severity", "")).upper() in {"HIGH", "CRITICAL"}] if any(w in q for w in ("critical", "high", "urgent")) else rows
        answer = f"There are **{len(filtered)}** matching open patient risk records among {len(rows)} returned.\n\n" + ("\n".join(f"- {r.get('severity') or 'Severity not recorded'} — {r.get('first_name','')} {r.get('last_name','')} ({r['patient_id']}), {r.get('risk_type')}, {r.get('hospital_name') or r.get('hospital_id')}; status {r.get('status')}." for r in filtered[:20]) if filtered else "No matching records were returned.")
    else:
        examples=[]
        for r in rows[:18]:
            key=next((r.get(k) for k in ("patient_id","shipment_id","device_id","ticket_id","work_order_id","inventory_id","alert_id","hospital_id","session_id") if r.get(k)),"record")
            name=" ".join(str(r.get(k) or "") for k in ("first_name","last_name")).strip()
            status=next((r.get(k) for k in ("session_status","operational_status","shipment_status","event_status","status","alert_status","discharge_status") if r.get(k)),"status not recorded")
            place=r.get("hospital_name") or r.get("destination_city") or r.get("city") or r.get("distribution_center_id")
            examples.append(f"- {name+' ('+str(key)+')' if name else str(key)} — {status}{', '+str(place) if place else ''}.")
        answer=f"I queried **{len(rows)}** live {LABELS[dataset]} records."+("\n\n"+"\n".join(examples) if examples else " No matching records were returned.")
        if len(rows)>=150: answer+="\n\nThe result is limited to 150 records; it is not a complete count."
    if len(datasets)>1:
        answer += "\n\nAdditional live facility context was also retrieved from: " + ", ".join(datasets[1:]) + "."
    return answer, evidence, invoked


@router.post("/chat")
def chat(body: ChatBody, request: Request):
    actor = get_actor(request)
    if actor.get("role") not in ROLE_DATASETS:
        raise HTTPException(status_code=403, detail={"error": "Copilot is unavailable for this role."})
    # Owner identity and role come only from the verified signed session token.
    authenticated_owner(actor)
    if body.conversation_id is None:
        conversation_id = new_conversation_id()
        previous_messages: list[dict[str, str]] = []
        expected_version = None
    else:
        conversation_id = body.conversation_id
        previous_messages, expected_version = load_conversation(conversation_id, actor)
    question = body.message.strip()
    messages = [*previous_messages, {"role": "user", "content": question}]
    user_messages = [item["content"] for item in messages if item["role"] == "user"]
    settings=get_settings(); key=settings.openai_api_key.strip()

    def persist(answer: str) -> str:
        save_exchange(
            conversation_id=conversation_id,
            actor=actor,
            previous_messages=previous_messages,
            expected_version=expected_version,
            user_message=question,
            assistant_message=answer,
        )
        return str(conversation_id)

    if settings.carecompass_enable_gemini:
        from app.gemini_provider import GeminiProviderError, generate_with_tools, provider_api_key

        if not settings.gemini_provider_configured:
            provider = "Vertex AI" if settings.google_genai_use_vertexai else "Gemini Developer API"
            requirement = (
                "project, location and runtime credentials"
                if settings.google_genai_use_vertexai else "a server-side GEMINI_API_KEY"
            )
            raise HTTPException(status_code=503, detail={"error":f"{provider} is not ready. Verify {requirement} and GEMINI_MODEL."})
        if settings.carecompass_local_database_only and not settings.gemini_enabled_for_local:
            raise HTTPException(status_code=503, detail={"error":"Gemini Copilot is disabled outside the configured isolated local database."})

        def execute_gemini_tool(name: str, args: dict[str, Any]):
            try:
                value, label = _call_tool(name, args, actor, request, user_messages)
                return model_context_for_tool(name, args, actor, value), label
            except HTTPException:
                return {"error": "The requested read-only tool was not available."}, f"{name} unavailable"

        try:
            answer, invoked = generate_with_tools(
                use_vertexai=settings.google_genai_use_vertexai,
                api_key=provider_api_key(settings),
                project=settings.google_cloud_project.strip(),
                location=settings.google_cloud_location.strip(),
                model=settings.gemini_model.strip(),
                system_instruction=_system_prompt(actor, vertex_only=True),
                messages=messages,
                tools=_available_tools(actor, include_agent_workspaces=False),
                tool_executor=execute_gemini_tool,
            )
            saved_id = persist(answer)
            log.info("Copilot Gemini response role=%s conversation=%s tools=%s",
                     actor.get("role"), saved_id, ",".join(invoked))
            return {"answer":answer, "conversation_id":saved_id,
                    "mode":"gemini_with_live_tools", "provider":"Gemini",
                    "provider_configured":True, "model":settings.gemini_model,
                    "tools_invoked":invoked}
        except GeminiProviderError as exc:
            log.warning("Copilot Gemini unavailable category=%s", type(exc).__name__)
            raise HTTPException(status_code=503, detail={"error":str(exc)}) from None
    if not key:
        answer,evidence,invoked=_offline_live_answer(question,messages,actor,request)
        saved_id = persist(answer)
        log.info("Copilot local data response role=%s conversation=%s tools=%s",actor.get("role"),saved_id,",".join(invoked))
        return {"answer":answer,"conversation_id":saved_id,"mode":"live_data_offline",
                "provider_configured":False,"model":None,"tools_invoked":invoked,"evidence":evidence}
    model=settings.openai_model.strip() or "gpt-4.1-mini"
    tools=_available_tools(actor)
    provider_messages=[{"role":"system","content":_system_prompt(actor)},*messages]
    invoked=[]
    seen_calls=set()
    try:
        for _ in range(4):
            result=_provider_request(key,model,provider_messages,tools)
            choices=result.get("choices") or []
            if not choices or not isinstance(choices[0].get("message"),dict):
                raise HTTPException(status_code=502,detail={"error":"The model provider returned no assistant message."})
            message=choices[0]["message"]; calls=message.get("tool_calls") or []
            if not calls:
                answer=message.get("content")
                if not isinstance(answer,str) or not answer.strip():
                    raise HTTPException(status_code=502,detail={"error":"The model provider returned an empty response."})
                answer = answer.strip()
                saved_id = persist(answer)
                log.info("Copilot model response role=%s conversation=%s tools=%s",actor.get("role"),saved_id,",".join(invoked))
                return {"answer":answer,"conversation_id":saved_id,"mode":"model_with_live_tools",
                        "provider_configured":True,"model":model,"tools_invoked":invoked}
            provider_messages.append(message)
            for call in calls[:4]:
                fn=call.get("function") or {}; name=fn.get("name","")
                try:
                    args=json.loads(fn.get("arguments") or "{}")
                    validation_error=validate_registered_tool_call(tools,name,args)
                    if validation_error:
                        output={"ok":False,"error":validation_error}
                        provider_messages.append({"role":"tool","tool_call_id":call.get("id",""),
                            "content":json.dumps(output,ensure_ascii=False)})
                        continue
                    fingerprint=(name,json.dumps(args,sort_keys=True,separators=(",",":"),default=str))
                    if fingerprint in seen_calls:
                        output={"ok":False,"error":"This identical tool request already ran. No duplicate query was performed."}
                        provider_messages.append({"role":"tool","tool_call_id":call.get("id",""),
                            "content":json.dumps(output,ensure_ascii=False)})
                        continue
                    seen_calls.add(fingerprint)
                    value,label=_call_tool(name,args,actor,request,user_messages); invoked.append(label)
                    output={"ok":True,"result":model_context_for_tool(name,args,actor,value)}
                except HTTPException:
                    output={"ok":False,"error":"The requested read-only tool was not available."}
                except (ValueError,TypeError,json.JSONDecodeError):
                    output={"ok":False,"error":"Tool arguments were invalid. No tool was run."}
                provider_messages.append({"role":"tool","tool_call_id":call.get("id",""),
                    "content":json.dumps(output,ensure_ascii=False,default=str)[:30000]})
        raise HTTPException(status_code=502,detail={"error":"The Copilot reached its tool-call limit before producing a final answer."})
    except HTTPException:
        raise
    except Exception as exc:
        log.error("Copilot orchestration failed role=%s exception=%s",actor.get("role"),type(exc).__name__)
        raise HTTPException(status_code=502,detail={"error":"Copilot could not complete this request. No operational action was performed."}) from None
