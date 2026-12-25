from __future__ import annotations

import json
from typing import Any

from pydantic import ValidationError

from app.gemini_provider import GeminiProviderError, generate_structured, provider_api_key
from app.h1.schemas import (
    AssessmentResponse,
    FactorReasoning,
    GeminiReasoning,
    GroundedExplanation,
    H1_REASONING_RESPONSE_SCHEMA,
    ReasoningResult,
)


class InvalidGeminiReasoning(GeminiProviderError):
    """Gemini output failed H1's evidence, policy, or schema checks."""


SYSTEM_INSTRUCTION = (
    "You are H1's evidence-grounded reasoning component. Interpret the supplied backend-coded patient "
    "and operational signals, identify supported co-occurrence and provided missing/conflicting context, "
    "and choose a contextual review order. Return exactly the required JSON schema. The deterministic "
    "priority groups cannot be changed: contextual order may only reorder factors within the same "
    "deterministic priority. Use only supplied factor references and reason codes. Do not infer diagnosis, "
    "clinical consequences, thresholds, or facts absent from the input. All model output is advisory; "
    "source rows and deterministic classifications remain authoritative. There are no tools."
)

MISSING_CONTEXT_TEXT = {
    "risk_register_empty": "No active risk-register rows were returned; absence of rows does not establish absence of risk.",
    "patient_acuity_missing": "Patient acuity is not recorded, so H1 cannot use it as context.",
    "therapy_source_unavailable": "Therapy records were not available under this role's read policy.",
    "device_alarm_source_unavailable": "Patient-linked device alarms were not available under this role's read policy.",
    "risk_score_thresholds_unconfigured": "No approved threshold policy is configured for interpreting the recorded risk score.",
    "recorded_severity_missing": "At least one active risk-register row has no recorded severity.",
    "evidence_timestamp_unavailable": "At least one evidence row has no usable source timestamp.",
    "conflicting_recorded_severity": "Matching risk-register entries have conflicting recorded severity labels.",
}

REASON_TEXT = {
    "recorded_risk_severity": (
        "This risk-register row is a source-recorded signal. H1 preserves its recorded priority "
        "and does not calculate clinical severity."
    ),
    "conflicting_risk_severity": (
        "Related risk-register rows disagree on severity. H1 does not resolve that conflict; "
        "a reviewer should reconcile the source records."
    ),
    "recorded_patient_acuity": (
        "Recorded acuity is contextual information, not a new H1 risk score or diagnosis."
    ),
    "missed_therapy_session": (
        "The source marks this therapy session as missed. Verify the record and determine any follow-up "
        "through the authorised care workflow."
    ),
    "overdue_therapy_session": (
        "The scheduled time has passed and the session is not marked complete or cancelled. Verify "
        "the current schedule and status with the care team."
    ),
    "active_device_alarm": (
        "An active alarm is linked to an active patient-device assignment. Verify the alarm and follow "
        "the facility's approved device-response process."
    ),
    "co_occurring_signals_for_joint_human_review": (
        "Gemini grouped these independently recorded signals for joint human review. This grouping "
        "does not create a combined severity or clinical conclusion."
    ),
}


def _missing_context_codes(assessment: AssessmentResponse) -> list[str]:
    warnings = assessment.data_quality_warnings
    codes: set[str] = {"risk_score_thresholds_unconfigured"}
    if not any(factor.category == "recorded_risk" for factor in assessment.factors):
        codes.add("risk_register_empty")
    if not any(factor.category == "recorded_acuity" for factor in assessment.factors):
        codes.add("patient_acuity_missing")
    if any(warning.startswith("Therapy records are not available") for warning in warnings):
        codes.add("therapy_source_unavailable")
    if any(warning.startswith("Patient-linked device alarms are not available") for warning in warnings):
        codes.add("device_alarm_source_unavailable")
    if any(warning.startswith("Risk entry ") and "no recorded severity" in warning for warning in warnings):
        codes.add("recorded_severity_missing")
    if any(
        evidence.data_quality == "timestamp_unavailable"
        for factor in assessment.factors
        for evidence in factor.evidence
    ):
        codes.add("evidence_timestamp_unavailable")
    if any(factor.conflict_detected for factor in assessment.factors):
        codes.add("conflicting_recorded_severity")
    return sorted(codes)


def _reasoning_payload(assessment: AssessmentResponse) -> dict[str, Any]:
    return {
        "signals": [
            {
                "ref": factor.factor_ref,
                "factor_code": factor.factor_code,
                "domain": factor.category,
                "source_priority": factor.priority,
                "conflict_detected": factor.conflict_detected,
                "conflict_evidence_refs": factor.conflict_evidence_refs,
                "source_timestamp_available": all(
                    evidence.data_quality != "timestamp_unavailable"
                    for evidence in factor.evidence
                ),
            }
            for factor in assessment.factors
        ],
        "missing_context_codes": _missing_context_codes(assessment),
        "deterministic_priority_groups": [
            {
                "priority": priority,
                "refs": [factor.factor_ref for factor in assessment.factors if factor.priority == priority],
            }
            for priority in ("critical", "high", "moderate", "low", "unspecified")
            if any(factor.priority == priority for factor in assessment.factors)
        ],
    }


def _expected_reason(factor) -> str:
    if factor.category == "recorded_risk":
        return "conflicting_risk_severity" if factor.conflict_detected else "recorded_risk_severity"
    if factor.category == "recorded_acuity":
        return "recorded_patient_acuity"
    if factor.category == "therapy_signal":
        return "missed_therapy_session" if factor.factor_code == "therapy_missed" else "overdue_therapy_session"
    return "active_device_alarm"


def _validate_reasoning(assessment: AssessmentResponse, output: GeminiReasoning) -> None:
    factors = {factor.factor_ref: factor for factor in assessment.factors}
    expected_refs = set(factors)
    interpretations = output.factor_interpretations
    if {item.factor_ref for item in interpretations} != expected_refs or len(interpretations) != len(expected_refs):
        raise InvalidGeminiReasoning("Gemini did not explain each deterministic factor exactly once.")

    for item in interpretations:
        factor = factors[item.factor_ref]
        if item.reason_code != _expected_reason(factor):
            raise InvalidGeminiReasoning("Gemini selected an unsupported interpretation for a factor.")
        if (
            len(item.evidence_refs) != len(set(item.evidence_refs))
            or item.factor_ref not in item.evidence_refs
            or not set(item.evidence_refs).issubset(expected_refs)
        ):
            raise InvalidGeminiReasoning("Gemini returned an unsupported evidence reference.")
        related_conflicts = set(factor.conflict_evidence_refs)
        if factor.conflict_detected and not related_conflicts.issubset(set(item.evidence_refs)):
            raise InvalidGeminiReasoning("Gemini omitted evidence for a conflicting severity.")

    distinct_domains = {factor.category for factor in assessment.factors}
    if len(distinct_domains) > 1:
        if not any(
            len(set(synthesis.factor_refs)) == len(synthesis.factor_refs)
            and len({factors[ref].category for ref in synthesis.factor_refs if ref in factors}) > 1
            and set(synthesis.factor_refs).issubset(expected_refs)
            for synthesis in output.signal_syntheses
        ):
            raise InvalidGeminiReasoning("Gemini did not synthesize the available cross-domain signals.")
    for synthesis in output.signal_syntheses:
        if (
            len(set(synthesis.factor_refs)) != len(synthesis.factor_refs)
            or not set(synthesis.factor_refs).issubset(expected_refs)
            or len({factors[ref].category for ref in synthesis.factor_refs}) < 2
        ):
            raise InvalidGeminiReasoning("Gemini returned an unsupported signal synthesis.")

    expected_missing = set(_missing_context_codes(assessment))
    if set(output.missing_context_codes) != expected_missing or len(output.missing_context_codes) != len(expected_missing):
        raise InvalidGeminiReasoning("Gemini omitted or invented a missing-context finding.")

    contextual_order = output.contextual_priority_refs
    if len(contextual_order) != len(expected_refs) or set(contextual_order) != expected_refs:
        raise InvalidGeminiReasoning("Gemini returned an invalid contextual review order.")
    order_priorities = [factors[ref].priority for ref in contextual_order]
    original_priority_order = {
        "critical": 0, "high": 1, "moderate": 2, "low": 3, "unspecified": 4,
    }
    if order_priorities != sorted(order_priorities, key=original_priority_order.__getitem__):
        raise InvalidGeminiReasoning("Gemini attempted to override deterministic priority.")


def _render_reasoning(
    assessment: AssessmentResponse,
    output: GeminiReasoning,
    *,
    provider: str,
) -> ReasoningResult:
    refs = {factor.factor_ref for factor in assessment.factors}
    factor_explanations = [
        GroundedExplanation(
            factor_refs=[item.factor_ref],
            explanation_code=item.reason_code,
            explanation=REASON_TEXT[item.reason_code],
            evidence_refs=[ref for ref in item.evidence_refs if ref in refs],
        )
        for item in output.factor_interpretations
    ]
    syntheses = [
        GroundedExplanation(
            factor_refs=item.factor_refs,
            explanation_code=item.reason_code,
            explanation=REASON_TEXT[item.reason_code],
            evidence_refs=item.factor_refs,
        )
        for item in output.signal_syntheses
    ]
    missing_context = [
        GroundedExplanation(
            factor_refs=[],
            explanation_code=code,
            explanation=MISSING_CONTEXT_TEXT[code],
            evidence_refs=[],
        )
        for code in output.missing_context_codes
    ]
    return ReasoningResult(
        provider=provider,
        status="mock" if provider == "mock" else "complete",
        factor_explanations=factor_explanations,
        signal_syntheses=syntheses,
        missing_context=missing_context,
        contextual_priority_refs=output.contextual_priority_refs,
    )


def _mock_output(assessment: AssessmentResponse) -> GeminiReasoning:
    interpretations = [
        FactorReasoning(
            factor_ref=factor.factor_ref,
            reason_code=_expected_reason(factor),
            evidence_refs=factor.conflict_evidence_refs or [factor.factor_ref],
        )
        for factor in assessment.factors
    ]
    domain_refs: dict[str, list[str]] = {}
    for factor in assessment.factors:
        domain_refs.setdefault(factor.category, []).append(factor.factor_ref)
    distinct_domains = list(domain_refs.values())
    synthesis = []
    if len(distinct_domains) > 1:
        synthesis = [{
            "factor_refs": [refs[0] for refs in distinct_domains],
            "reason_code": "co_occurring_signals_for_joint_human_review",
        }]
    return GeminiReasoning(
        factor_interpretations=interpretations,
        signal_syntheses=synthesis,
        missing_context_codes=_missing_context_codes(assessment),
        contextual_priority_refs=[factor.factor_ref for factor in assessment.factors],
    )


def mock_reasoning(assessment: AssessmentResponse) -> ReasoningResult:
    """Explicit local-only mock; this function never calls a model or network."""
    output = _mock_output(assessment)
    _validate_reasoning(assessment, output)
    return _render_reasoning(assessment, output, provider="mock")


def vertex_reasoning(assessment: AssessmentResponse, settings: Any) -> ReasoningResult:
    """Invoke native Vertex structured output and accept only evidence-bound reasoning."""
    signals = _reasoning_payload(assessment)
    if len(assessment.factors) > 50:
        raise InvalidGeminiReasoning("H1 reasoning context exceeds its bounded factor limit.")
    raw = generate_structured(
        project=settings.google_cloud_project.strip(),
        location=settings.google_cloud_location.strip(),
        api_key=provider_api_key(settings),
        model=settings.gemini_model.strip(),
        system_instruction=SYSTEM_INSTRUCTION,
        prompt=json.dumps(signals, separators=(",", ":")),
        response_schema=H1_REASONING_RESPONSE_SCHEMA,
        request_timeout_ms=30_000,
        max_transient_retries=1,
    )
    try:
        output = GeminiReasoning.model_validate_json(raw)
    except (ValidationError, ValueError):
        raise InvalidGeminiReasoning("Gemini returned an invalid structured response.") from None
    _validate_reasoning(assessment, output)
    return _render_reasoning(assessment, output, provider="vertex_ai")
