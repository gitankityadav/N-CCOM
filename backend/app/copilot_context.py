"""Explicit provider-context field projections for Sarah Copilot tools."""
from __future__ import annotations

from typing import Any


MODEL_TOOL_ROW_LIMIT = 12

# Two roles can see the same dataset in different care scopes. Unknown columns
# are omitted by construction; extend these sets only with an explicit review.
DATASET_FIELDS: dict[str, dict[str, frozenset[str]]] = {
    "nursing_workforce": {
        "Head Nurse": frozenset({"nurse_id", "full_name", "specialty", "shift", "employment_status",
                                "patient_assignment_capacity", "current_patient_load", "active_assignment_count", "hospital_name"}),
    },
    "patient_alerts": {
        "Head Nurse": frozenset({"risk_id", "patient_id", "first_name", "last_name", "risk_type", "severity",
                                "status", "hospital_id", "hospital_name", "acuity_level"}),
        "Nurse": frozenset({"patient_id", "risk_type", "severity", "status", "acuity_level"}),
    },
    "patients": {
        "Head Nurse": frozenset({"patient_id", "first_name", "last_name", "primary_condition", "acuity_level",
                                "risk_score", "discharge_status", "hospital_id", "hospital_name", "assigned_nurse"}),
    },
    "my_care": {
        "Nurse": frozenset({"patient_id", "acuity_level", "risk_score", "discharge_status", "hospital_id", "hospital_name", "assigned_nurse"}),
    },
    "facilities": {
        "Head Nurse": frozenset({"hospital_id", "hospital_name", "city", "state", "total_beds", "icu_beds", "icu_occupied_beds", "operational_status"}),
        "Nurse": frozenset({"hospital_id", "hospital_name", "city", "state", "operational_status"}),
        "Logistics Manager": frozenset({"hospital_id", "hospital_name", "city", "state", "operational_status"}),
        "Technician": frozenset({"hospital_id", "hospital_name", "city", "state", "operational_status"}),
        "Doctor": frozenset({"hospital_id", "hospital_name", "city", "state", "icu_beds", "icu_occupied_beds", "operational_status"}),
        "Administrator": frozenset({"hospital_id", "hospital_name", "city", "state", "total_beds", "icu_beds", "icu_occupied_beds", "operational_status"}),
        "Auditor": frozenset({"hospital_id", "hospital_name", "city", "state", "total_beds", "icu_beds", "icu_occupied_beds", "operational_status"}),
        "Clinical Dispatcher": frozenset({"hospital_id", "hospital_name", "city", "state", "total_beds", "icu_beds", "icu_occupied_beds", "operational_status"}),
    },
    "therapy": {
        "Head Nurse": frozenset({"session_id", "patient_id", "first_name", "last_name", "scheduled_datetime_utc", "session_status", "hospital_id", "hospital_name"}),
        "Nurse": frozenset({"session_id", "patient_id", "scheduled_datetime_utc", "session_status", "hospital_id"}),
        "Doctor": frozenset({"session_id", "patient_id", "first_name", "last_name", "scheduled_datetime_utc", "session_status", "hospital_id", "hospital_name"}),
        "Administrator": frozenset({"session_id", "patient_id", "first_name", "last_name", "scheduled_datetime_utc", "session_status", "hospital_id", "hospital_name"}),
        "Auditor": frozenset({"session_id", "patient_id", "first_name", "last_name", "scheduled_datetime_utc", "session_status", "hospital_id", "hospital_name"}),
        "Clinical Dispatcher": frozenset({"session_id", "patient_id", "first_name", "last_name", "scheduled_datetime_utc", "session_status", "hospital_id", "hospital_name"}),
    },
    "devices": {
        "Head Nurse": frozenset({"device_id", "manufacturer", "model", "device_type", "operational_status", "hospital_id", "location_unit", "health_score", "hospital_name"}),
        "Nurse": frozenset({"device_id", "device_type", "operational_status", "hospital_id", "location_unit", "health_score", "hospital_name"}),
        "Technician": frozenset({"device_id", "manufacturer", "model", "device_type", "operational_status", "hospital_id", "location_unit", "health_score", "hospital_name"}),
        "Doctor": frozenset({"device_id", "device_type", "operational_status", "hospital_id", "location_unit", "health_score", "hospital_name"}),
        "Administrator": frozenset({"device_id", "manufacturer", "model", "device_type", "operational_status", "hospital_id", "location_unit", "health_score", "hospital_name"}),
        "Auditor": frozenset({"device_id", "manufacturer", "model", "device_type", "operational_status", "hospital_id", "location_unit", "health_score", "hospital_name"}),
        "Clinical Dispatcher": frozenset({"device_id", "device_type", "operational_status", "hospital_id", "location_unit", "health_score", "hospital_name"}),
    },
    "device_alarms": {
        role: frozenset({"alarm_id", "device_id", "hospital_id", "triggered_datetime_utc", "alarm_type", "severity", "status", "ticket_id", "device_type", "operational_status", "hospital_name"})
        for role in ("Head Nurse", "Nurse", "Technician", "Doctor", "Administrator", "Auditor", "Clinical Dispatcher")
    },
    "maintenance": {
        role: frozenset({"record_type", "record_id", "device_id", "status", "assigned_technician_id", "outcome"})
        for role in ("Head Nurse", "Technician", "Administrator", "Auditor", "Clinical Dispatcher")
    },
    "logistics": {
        role: frozenset({"shipment_id", "shipment_status", "priority", "estimated_delivery_utc", "destination_city", "destination_state", "destination_hospital_id", "distribution_center_id", "supply_category", "item_description"})
        for role in ("Head Nurse", "Logistics Manager", "Administrator", "Auditor", "Clinical Dispatcher")
    },
    "shipment_events": {
        role: frozenset({"shipment_event_id", "shipment_id", "event_status", "event_datetime_utc", "recorded_by", "shipment_status", "priority", "destination_city", "destination_state", "destination_hospital_id"})
        for role in ("Head Nurse", "Logistics Manager", "Administrator", "Auditor", "Clinical Dispatcher")
    },
    "distribution_centers": {
        role: frozenset({"distribution_center_id", "name", "city", "state", "operational_status"})
        for role in ("Head Nurse", "Logistics Manager", "Administrator", "Auditor", "Clinical Dispatcher")
    },
    "suppliers": {
        role: frozenset({"supplier_id", "supplier_name", "supplier_category", "status"})
        for role in ("Head Nurse", "Logistics Manager", "Administrator", "Auditor", "Clinical Dispatcher")
    },
    "inventory": {
        role: frozenset({"inventory_id", "item_name", "distribution_center_id", "on_hand_qty", "reserved_qty", "available_qty", "reorder_threshold"})
        for role in ("Head Nurse", "Logistics Manager", "Administrator", "Auditor", "Clinical Dispatcher")
    },
    "resilience": {
        role: frozenset({"alert_id", "alert_type", "severity", "alert_status", "title", "affected_city", "affected_state", "hospital_id", "response_action"})
        for role in ("Head Nurse", "Technician", "Doctor", "Administrator", "Auditor", "Clinical Dispatcher")
    },
}

H6_RANKING_FIELDS = frozenset({
    "nurse_id", "nurse_name", "specialty", "shift", "score", "reason", "reasons", "patient_context_flags",
    "remaining_capacity", "current_load", "capacity", "is_current_assignment",
})
H6_TOP_LEVEL_FIELDS = frozenset({
    "agent", "mode", "requested_specialty", "ranked_candidates", "excluded_candidates", "patient_context", "limitations",
})
H6_CONTEXT_FIELDS = frozenset({"overdue_sessions", "open_device_alarms", "high_risk_register_entries"})
PATIENT_WORKSPACE_FIELDS = frozenset({
    "patient_id", "acuity_level", "risk_score", "discharge_status", "hospital_id",
})
SESSION_WORKSPACE_FIELDS = frozenset({"session_id", "patient_id", "scheduled_datetime_utc", "session_status"})
ALARM_WORKSPACE_FIELDS = frozenset({"alarm_id", "device_id", "hospital_id", "alarm_type", "severity", "status", "triggered_datetime_utc"})
RISK_WORKSPACE_FIELDS = frozenset({"risk_id", "patient_id", "risk_type", "severity", "status", "hospital_id"})


def _project(record: Any, fields: frozenset[str]) -> dict[str, Any]:
    if not isinstance(record, dict):
        return {}
    return {key: value for key, value in record.items() if key in fields}


def validate_registered_tool_call(tools: list[dict[str, Any]], name: str, args: Any) -> str | None:
    """Validate provider arguments against this request's actual role-scoped tool registry."""
    declaration = next((item.get("function", {}) for item in tools
                        if (item.get("function", {}).get("name") == name)), None)
    if declaration is None:
        return "Tool is not registered for this request."
    if not isinstance(args, dict):
        return "Tool arguments must be an object."
    schema = declaration.get("parameters") or {}
    properties = schema.get("properties") or {}
    if schema.get("additionalProperties") is False and set(args) - set(properties):
        return "Tool arguments contain unregistered fields."
    if any(key not in args for key in schema.get("required", [])):
        return "Tool arguments are missing required fields."
    for key, value in args.items():
        spec = properties.get(key)
        if spec is None:
            continue
        expected = spec.get("type")
        if expected == "string" and not isinstance(value, str):
            return "Tool argument type is invalid."
        if expected == "string" and len(value) > spec.get("maxLength", 10_000):
            return "Tool argument exceeds its allowed length."
        if expected == "string" and "enum" in spec and value not in spec["enum"]:
            return "Tool argument is not an allowed value."
    return None


def _workspace_record_fields(section: str) -> frozenset[str]:
    lowered = section.casefold()
    if "patient" in lowered:
        return PATIENT_WORKSPACE_FIELDS
    if "therapy" in lowered or "session" in lowered or "care_plan" in lowered:
        return SESSION_WORKSPACE_FIELDS
    if "alarm" in lowered:
        return ALARM_WORKSPACE_FIELDS
    if "risk" in lowered or "alert" in lowered:
        return RISK_WORKSPACE_FIELDS
    return frozenset()


def model_context_for_tool(name: str, args: dict[str, Any], actor: dict[str, Any], value: Any) -> dict[str, Any]:
    """Project backend tool output to the smallest role- and tool-specific model payload."""
    role = str(actor.get("role") or "")
    if name == "search_care_compass_data":
        dataset = str(args.get("dataset") or "")
        fields = DATASET_FIELDS.get(dataset, {}).get(role, frozenset())
        rows = value.get("records", []) if isinstance(value, dict) else []
        if not isinstance(rows, list):
            rows = []
        return {
            "source": "Care Compass records",
            "dataset": dataset if fields else "unavailable",
            "returned": int(value.get("returned", 0)) if fields and isinstance(value, dict) else 0,
            "records": [_project(row, fields) for row in rows[:MODEL_TOOL_ROW_LIMIT]] if fields else [],
            "omitted_count": max(0, len(rows) - MODEL_TOOL_ROW_LIMIT) if fields else 0,
        }
    if name == "get_h6_nurse_recommendations" and role == "Head Nurse" and isinstance(value, dict):
        result = {key: value[key] for key in H6_TOP_LEVEL_FIELDS if key in value}
        for key in ("ranked_candidates", "excluded_candidates"):
            if isinstance(result.get(key), list):
                result[key] = [_project(row, H6_RANKING_FIELDS) for row in result[key][:MODEL_TOOL_ROW_LIMIT]]
                result[f"{key}_omitted_count"] = max(0, len(value[key]) - MODEL_TOOL_ROW_LIMIT)
        if isinstance(result.get("patient_context"), dict):
            result["patient_context"] = _project(result["patient_context"], H6_CONTEXT_FIELDS)
        return result
    if name == "invoke_existing_sarah_agent" and role == "Head Nurse" and isinstance(value, dict):
        output = {key: value[key] for key in ("agent", "mode", "notice") if key in value}
        if isinstance(value.get("summary"), dict):
            output["summary"] = {str(key): count for key, count in value["summary"].items()
                                 if isinstance(count, (int, float)) and not isinstance(count, bool)}
        if isinstance(value.get("records"), list):
            fields = _workspace_record_fields(str(value.get("agent") or ""))
            output["records"] = [_project(row, fields) for row in value["records"][:MODEL_TOOL_ROW_LIMIT]]
            output["records_omitted_count"] = max(0, len(value["records"]) - MODEL_TOOL_ROW_LIMIT)
        if isinstance(value.get("sections"), list):
            output["sections"] = []
            for section in value["sections"]:
                if not isinstance(section, dict):
                    continue
                name_label = str(section.get("name") or "")
                fields = _workspace_record_fields(name_label)
                rows = section.get("records") if isinstance(section.get("records"), list) else []
                output["sections"].append({
                    "name": name_label,
                    "records": [_project(row, fields) for row in rows[:MODEL_TOOL_ROW_LIMIT]],
                    "omitted_count": max(0, len(rows) - MODEL_TOOL_ROW_LIMIT),
                })
        return output
    return {"error": "No approved model context is defined for this tool."}
