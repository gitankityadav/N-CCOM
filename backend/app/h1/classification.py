from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

from app.h1.schemas import AssessmentResponse, Evidence, Priority, RiskFactor


PRIORITY_ORDER = {
    "critical": 0,
    "high": 1,
    "moderate": 2,
    "low": 3,
    "unspecified": 4,
}
KNOWN_PRIORITIES = frozenset(PRIORITY_ORDER) - {"unspecified"}
INACTIVE_STATUSES = frozenset({"resolved", "closed", "inactive", "cleared", "complete", "completed", "cancelled", "canceled"})
MISSED_STATUSES = frozenset({"missed"})


def _text(value: Any) -> str:
    return str(value).strip() if value is not None else ""


def priority_from_source(value: Any) -> Priority:
    normalized = _text(value).casefold()
    return normalized if normalized in KNOWN_PRIORITIES else "unspecified"  # type: ignore[return-value]


def _observed_at(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str) and value.strip():
        try:
            parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        return None
    return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed


def _evidence(
    table: str,
    record_id: Any,
    field: str,
    value: Any,
    observed_at: Any,
    *,
    conflicting: bool = False,
) -> Evidence:
    timestamp = _observed_at(observed_at)
    return Evidence(
        source_table=table,
        source_record_id=_text(record_id) or "record_id_unavailable",
        field=field,
        value=_text(value) or "not recorded",
        observed_at=timestamp,
        data_quality="conflicting" if conflicting else ("recorded" if timestamp else "timestamp_unavailable"),
    )


def _is_active(status: Any) -> bool:
    return _text(status).casefold() not in INACTIVE_STATUSES


def assess_context(context: dict[str, Any], *, assessed_at: datetime | None = None) -> AssessmentResponse:
    """Translate observed records into review signals without inventing thresholds."""
    at = assessed_at or datetime.now(timezone.utc)
    risk_rows = context.get("risk_register") or []
    severity_by_type: dict[str, set[str]] = defaultdict(set)
    for row in risk_rows:
        if _is_active(row.get("status")):
            key = _text(row.get("risk_type")).casefold()
            severity = _text(row.get("severity")).casefold()
            if key and severity:
                severity_by_type[key].add(severity)

    factors: list[RiskFactor] = []
    for row in risk_rows:
        if not _is_active(row.get("status")):
            continue
        risk_type = _text(row.get("risk_type")) or "Risk type not recorded"
        conflict = len(severity_by_type[risk_type.casefold()]) > 1
        severity = _text(row.get("severity"))
        factors.append(RiskFactor(
            factor_ref="",
            factor_code="recorded_risk_register",
            category="recorded_risk",
            label=f"Recorded risk: {risk_type}",
            priority="unspecified" if conflict else priority_from_source(severity),
            conflict_detected=conflict,
            evidence=[
                _evidence(
                    "risk_register",
                    row.get("risk_id"),
                    "risk_type",
                    risk_type,
                    row.get("observed_at"),
                ),
                _evidence(
                    "risk_register",
                    row.get("risk_id"),
                    "severity",
                    severity or "not recorded",
                    row.get("observed_at"),
                    conflicting=conflict,
                ),
            ],
        ))

    acuity = _text(context.get("patient", {}).get("acuity_level"))
    if acuity:
        factors.append(RiskFactor(
            factor_ref="",
            factor_code="recorded_patient_acuity",
            category="recorded_acuity",
            label=f"Recorded patient acuity: {acuity}",
            priority=priority_from_source(acuity),
            evidence=[_evidence(
                "patients",
                context.get("patient", {}).get("patient_id"),
                "acuity_level",
                acuity,
                context.get("patient", {}).get("observed_at"),
            )],
        ))

    for row in context.get("therapy_sessions") or []:
        status = _text(row.get("session_status"))
        scheduled = _observed_at(row.get("scheduled_datetime_utc"))
        is_missed = status.casefold() in MISSED_STATUSES
        is_overdue = bool(scheduled and scheduled < at and _is_active(status))
        if not is_missed and not is_overdue:
            continue
        label = "Therapy session recorded as missed" if is_missed else "Scheduled therapy session is overdue"
        facts = [f"session_status={status or 'not recorded'}"]
        if scheduled:
            facts.append(f"scheduled_datetime_utc={scheduled.isoformat()}")
        factors.append(RiskFactor(
            factor_ref="",
            factor_code="therapy_missed" if is_missed else "therapy_overdue",
            category="therapy_signal",
            label=label,
            priority="unspecified",
            evidence=[_evidence(
                "therapy_sessions",
                row.get("session_id"),
                "session_status and scheduled_datetime_utc",
                "; ".join(facts),
                row.get("scheduled_datetime_utc"),
            )],
        ))

    for row in context.get("device_alarms") or []:
        if not _is_active(row.get("status")):
            continue
        severity = _text(row.get("severity"))
        alarm_type = _text(row.get("alarm_type")) or "type not recorded"
        factors.append(RiskFactor(
            factor_ref="",
            factor_code="device_alarm",
            category="device_signal",
            label=f"Open device alarm: {alarm_type}",
            priority=priority_from_source(severity),
            evidence=[_evidence(
                "device_alarms",
                row.get("alarm_id"),
                "severity and status",
                f"severity={severity or 'not recorded'}; status={_text(row.get('status')) or 'not recorded'}",
                row.get("triggered_datetime_utc"),
            )],
        ))

    factors.sort(key=lambda item: (
        PRIORITY_ORDER[item.priority],
        item.category,
        item.evidence[0].source_record_id,
    ))
    factors = [
        factor.model_copy(update={"factor_ref": f"F{index}"})
        for index, factor in enumerate(factors, start=1)
    ]
    conflict_groups: dict[str, list[str]] = defaultdict(list)
    for factor in factors:
        if factor.conflict_detected:
            risk_type = factor.label[len("Recorded risk: "):].casefold().strip()
            conflict_groups[risk_type].append(factor.factor_ref)
    factors = [
        factor.model_copy(update={
            "conflict_evidence_refs": conflict_groups.get(
                factor.label[len("Recorded risk: "):].casefold().strip(), [],
            ) if factor.conflict_detected else [],
        })
        for factor in factors
    ]
    warnings = list(context.get("data_quality_warnings") or [])
    for row in risk_rows:
        if not _text(row.get("severity")):
            warnings.append(f"Risk entry {row.get('risk_id') or 'without an ID'} has no recorded severity.")
    if not _text(context.get("patient", {}).get("acuity_level")):
        warnings.append("Patient acuity is not recorded; no acuity-derived priority can be assigned.")
    if not context.get("risk_register"):
        warnings.append("No active risk-register entry was returned; this is not evidence that the patient has no risks.")
    if context.get("patient", {}).get("risk_score") is not None:
        warnings.append("The recorded risk_score is not interpreted because no approved threshold policy is configured.")
    else:
        warnings.append("No approved clinical risk-score thresholds are configured.")

    return AssessmentResponse(
        assessment_id=context["assessment_id"],
        patient_id=context["patient"]["patient_id"],
        assessed_at=at,
        mode="vertex_unavailable",
        provider_status="not_configured",
        agent_status="degraded",
        provider_error_code="configuration_incomplete",
        factors=factors,
        reasoning=None,
        limitations=[
            "Priorities reflect source-recorded severity or acuity only; H1 does not calculate clinical thresholds.",
            "Therapy and device observations are operational signals and are not clinical triage.",
            "Patient supply and logistics records are not included because a verified patient-to-shipment mapping is unavailable.",
            "All results require review by an authorised clinician.",
        ],
        data_quality_warnings=list(dict.fromkeys(warnings)),
    )
