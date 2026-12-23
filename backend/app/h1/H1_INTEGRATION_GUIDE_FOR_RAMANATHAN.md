# H1 Integration Guide for Ramanathan

## What is already integrated

The H1 router is registered in `backend/app/main.py`; no additional `include_router` change is required. H1 is not connected to a frontend screen or Sarah workflow. The agent is available through two authenticated HTTP endpoints.

## Integration sequence

1. Keep the existing Care Compass sign-in flow and bearer token; do not add a separate H1 login.
2. From a Nurse, Doctor, or Head Nurse screen, call `POST /api/h1/assessments` with one `patient_id`.
3. Render each factor's `priority`, `evidence`, `data_quality`, and `review_status`. Display `limitations`, `data_quality_warnings`, `mode`, `provider_status`, `agent_status`, and any `provider_error_code`.
4. If `agent_status` is `degraded`, explain that AI reasoning is unavailable and show deterministic evidence only. If `agent_status` is `test_only`, clearly label the response as a local mock and do not present it as Gemini output.
5. Render structured reasoning only when present. Its explanation codes/text and evidence references are returned by server templates; show the supporting evidence references with explanations and cross-signal groupings.
6. Treat `human_review_required=true` as mandatory. Do not style `clinical_decision_made=false` as completed triage.
7. After qualified human review, call the patient-scoped review endpoint with `reviewed` or `escalation_requested`.
8. Handle 401/403/404/409/422/503 explicitly. Never fall back to fabricated preview data for an H1 assessment.

## Request examples

Assessment:

```http
POST /api/h1/assessments
Authorization: Bearer <existing-session-token>
Content-Type: application/json

{"patient_id":"<patient-id>"}
```

Review:

```http
POST /api/h1/patients/<patient-id>/assessments/<assessment-uuid>/review
Authorization: Bearer <existing-session-token>
Content-Type: application/json

{"status":"reviewed"}
```

An assessment response includes (synthetic shape):

```json
{
  "assessment_id": "47d38f4f-4daa-4d60-8750-c7bbd31f09d9",
  "patient_id": "<requested-patient-id>",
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
      "source_record_id": "<source-record-id>",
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
      "explanation": "<server-rendered explanation>",
      "evidence_refs": ["F1"]
    }],
    "signal_syntheses": [],
    "missing_context": [],
    "contextual_priority_refs": ["F1"]
  },
  "limitations": [],
  "data_quality_warnings": [],
  "clinical_decision_made": false,
  "human_review_required": true
}
```

In an unavailable/degraded response, `mode` is `vertex_unavailable`, `agent_status` is `degraded`, `reasoning` is `null`, and `provider_error_code` identifies the safe failure category. In local mock mode the response is `mock_mode` / `test_only`, never Vertex. The complete response and review examples are in [H1_API_CONTRACT.md](./H1_API_CONTRACT.md).

## Dependencies and configuration

No frontend or separate-service dependency is added. Backend requirements include FastAPI, Pydantic, psycopg, and `google-genai`. H1 uses existing server-side `CARECOMPASS_H1_MODE`, `CARECOMPASS_ENABLE_GEMINI`, `GOOGLE_GENAI_USE_VERTEXAI`, `GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_LOCATION`, and `GEMINI_MODEL` settings. Production uses Vertex via ADC/runtime managed identity; H1 does not use the Gemini Developer API or an OpenAI key. Reshma configures the approved project, region, model, runtime identity, and minimum Vertex invocation permission, then verifies a real synthetic staging call. No such values/connectivity are currently confirmed.

H1 requires DB access to patient/risk rows and write access to the existing audit log. Optional therapy/device rows are governed by current `table_read`.

## Important constraints

The endpoint requires H1 role grants and the existing table read policy. Do not broaden patient access policy to make an integration work. Do not submit a batch, clinical narrative, or model prompt. Logistics context is not mapped. Production use is blocked pending live schema and clinical/security review.
