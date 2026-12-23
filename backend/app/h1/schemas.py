from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


Priority = Literal["critical", "high", "moderate", "low", "unspecified"]
ReasoningCode = Literal[
    "recorded_risk_severity",
    "conflicting_risk_severity",
    "recorded_patient_acuity",
    "missed_therapy_session",
    "overdue_therapy_session",
    "active_device_alarm",
]
MissingContextCode = Literal[
    "risk_register_empty",
    "patient_acuity_missing",
    "therapy_source_unavailable",
    "device_alarm_source_unavailable",
    "risk_score_thresholds_unconfigured",
    "recorded_severity_missing",
    "evidence_timestamp_unavailable",
    "conflicting_recorded_severity",
]


class AssessmentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    patient_id: str = Field(min_length=1, max_length=80)


class ReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    status: Literal["reviewed", "escalation_requested"]


class Evidence(BaseModel):
    source_table: str
    source_record_id: str
    field: str
    value: str
    observed_at: datetime | None = None
    data_quality: Literal["recorded", "timestamp_unavailable", "conflicting"]


class RiskFactor(BaseModel):
    factor_ref: str
    factor_code: str
    category: Literal[
        "recorded_risk", "recorded_acuity", "therapy_signal", "device_signal",
    ]
    label: str
    priority: Priority
    evidence: list[Evidence] = Field(min_length=1)
    conflict_detected: bool = False
    conflict_evidence_refs: list[str] = Field(default_factory=list)
    review_status: Literal["human_review_required"] = "human_review_required"


class FactorReasoning(BaseModel):
    model_config = ConfigDict(extra="forbid")
    factor_ref: str = Field(min_length=1, max_length=12)
    reason_code: ReasoningCode
    evidence_refs: list[str] = Field(min_length=1, max_length=8)


class SignalSynthesis(BaseModel):
    model_config = ConfigDict(extra="forbid")
    factor_refs: list[str] = Field(min_length=2, max_length=50)
    reason_code: Literal["co_occurring_signals_for_joint_human_review"]


class GeminiReasoning(BaseModel):
    model_config = ConfigDict(extra="forbid")
    factor_interpretations: list[FactorReasoning] = Field(max_length=50)
    signal_syntheses: list[SignalSynthesis] = Field(max_length=25)
    missing_context_codes: list[MissingContextCode] = Field(max_length=8)
    contextual_priority_refs: list[str] = Field(max_length=50)


class GroundedExplanation(BaseModel):
    factor_refs: list[str]
    explanation_code: str
    explanation: str
    evidence_refs: list[str]


class ReasoningResult(BaseModel):
    provider: Literal["vertex_ai", "mock"]
    status: Literal["complete", "mock"]
    factor_explanations: list[GroundedExplanation]
    signal_syntheses: list[GroundedExplanation]
    missing_context: list[GroundedExplanation]
    contextual_priority_refs: list[str]


class AssessmentResponse(BaseModel):
    assessment_id: UUID
    patient_id: str
    assessed_at: datetime
    mode: Literal["mock", "vertex_ai", "vertex_unavailable"]
    provider_status: Literal["mock_mode", "available", "not_configured", "unavailable"]
    agent_status: Literal["test_only", "complete", "degraded"]
    provider_error_code: Literal[
        "configuration_incomplete", "authentication_failed", "quota_exhausted",
        "timeout", "provider_unavailable", "invalid_response", "context_limit",
    ] | None = None
    factors: list[RiskFactor]
    reasoning: ReasoningResult | None = None
    limitations: list[str]
    data_quality_warnings: list[str]
    clinical_decision_made: Literal[False] = False
    human_review_required: Literal[True] = True


H1_REASONING_RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "factor_interpretations": {
            "type": "array",
            "maxItems": 50,
            "items": {
                "type": "object",
                "properties": {
                    "factor_ref": {"type": "string"},
                    "reason_code": {"type": "string", "enum": list(ReasoningCode.__args__)},
                    "evidence_refs": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 8},
                },
                "required": ["factor_ref", "reason_code", "evidence_refs"],
                "additionalProperties": False,
            },
        },
        "signal_syntheses": {
            "type": "array",
            "maxItems": 25,
            "items": {
                "type": "object",
                "properties": {
                    "factor_refs": {"type": "array", "items": {"type": "string"}, "minItems": 2, "maxItems": 50},
                    "reason_code": {
                        "type": "string",
                        "enum": ["co_occurring_signals_for_joint_human_review"],
                    },
                },
                "required": ["factor_refs", "reason_code"],
                "additionalProperties": False,
            },
        },
        "missing_context_codes": {
            "type": "array",
            "items": {"type": "string", "enum": list(MissingContextCode.__args__)},
            "maxItems": 8,
        },
        "contextual_priority_refs": {
            "type": "array",
            "items": {"type": "string"},
            "maxItems": 50,
        },
    },
    "required": [
        "factor_interpretations", "signal_syntheses",
        "missing_context_codes", "contextual_priority_refs",
    ],
    "additionalProperties": False,
}
