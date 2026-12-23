# H1 API Contract

Both endpoints use the existing FastAPI service and require `Authorization: Bearer <Care Compass session token>`. Only Nurse, Doctor, and Head Nurse have H1 capabilities. Nurse reads are assignment-scoped. Request models reject unknown fields.

## Create an assessment

`POST /api/h1/assessments`

```json
{ "patient_id": "PATIENT-EXAMPLE" }
```

The response includes deterministic `factors`, source-linked `evidence`, `limitations`, `data_quality_warnings`, `clinical_decision_made: false`, and `human_review_required: true`. Each factor has a backend `factor_ref`, source `factor_code` and `category`, deterministic `priority`, `conflict_detected`, `conflict_evidence_refs`, and `review_status: "human_review_required"`.

When Vertex returns a valid response, `mode` is `vertex_ai`, `provider_status` is `available`, and `agent_status` is `complete`. A model `reasoning` object contains structured factor explanations, cross-signal groupings, missing-context explanations, and `contextual_priority_refs`. Explanation text is generated from server-controlled templates and each explanation carries its evidence references.

If Vertex is not configured or fails, the API still returns deterministic evidence with `mode: "vertex_unavailable"`, `agent_status: "degraded"`, a safe `provider_error_code`, and `reasoning: null`. Mock mode returns `mode: "mock"`, `provider_status: "mock_mode"`, `agent_status: "test_only"` and `reasoning.provider: "mock"`; it never represents a Gemini call.

Response status/value sets:

- `mode`: `vertex_ai`, `vertex_unavailable`, or `mock`.
- `provider_status`: `available`, `not_configured`, `unavailable`, or `mock_mode`.
- `agent_status`: `complete`, `degraded`, or `test_only`.
- `provider_error_code`: `configuration_incomplete`, `authentication_failed`, `quota_exhausted`, `timeout`, `provider_unavailable`, `invalid_response`, or `context_limit`; otherwise `null`.

Illustrative response shape (synthetic; not evidence of live connectivity):

```json
{
  "assessment_id": "47d38f4f-4daa-4d60-8750-c7bbd31f09d9",
  "patient_id": "PATIENT-EXAMPLE",
  "assessed_at": "2026-12-21T08:00:00Z",
  "mode": "vertex_ai",
  "provider_status": "available",
  "agent_status": "complete",
  "provider_error_code": null,
  "factors": [{
    "factor_ref": "F1",
    "factor_code": "recorded_risk_register",
    "category": "recorded_risk",
    "label": "Recorded risk: example",
    "priority": "high",
    "evidence": [{
      "source_table": "risk_register",
      "source_record_id": "RISK-EXAMPLE",
      "field": "severity",
      "value": "HIGH",
      "observed_at": "2026-12-20T10:00:00Z",
      "data_quality": "recorded"
    }],
    "conflict_detected": false,
    "conflict_evidence_refs": [],
    "review_status": "human_review_required"
  }],
  "reasoning": {
    "provider": "vertex_ai",
    "status": "complete",
    "factor_explanations": [{
      "factor_refs": ["F1"],
      "explanation_code": "recorded_risk_severity",
      "explanation": "This risk-register row is a source-recorded signal.",
      "evidence_refs": ["F1"]
    }],
    "signal_syntheses": [],
    "missing_context": [],
    "contextual_priority_refs": ["F1"]
  },
  "limitations": ["Priorities reflect source-recorded severity or acuity only."],
  "data_quality_warnings": [],
  "clinical_decision_made": false,
  "human_review_required": true
}
```

## Record human review

`POST /api/h1/patients/{patient_id}/assessments/{assessment_id}/review`

Request: `{"status":"reviewed"}` or `{"status":"escalation_requested"}`.

Response: `{"assessment_id":"...","patient_id":"...","review_status":"reviewed","recorded":true}`.

The assessment must exist in the audit log and the caller must still have patient access. This records human oversight only; it does not update the risk register or care plan.

## HTTP behavior

- `401`: missing, expired, or invalid bearer token.
- `403`: role lacks H1 capability or required data-read permission.
- `404`: patient is not found/in-scope, or assessment ID does not match the patient.
- `409`: patient is discharged/inactive.
- `422`: invalid UUID or request body.
- `503`: patient-context retrieval or required audit persistence could not complete.

Provider failures are represented as a degraded deterministic-only assessment, not a successful Gemini result. No endpoint supports bulk patient IDs, client-supplied evidence, free-text prompts, arbitrary tool requests, or model-authored patient facts.
