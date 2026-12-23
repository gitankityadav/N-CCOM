# H1 Patient Risk Assessment Agent

H1 is a read-only, human-supervised decision-support component in the Care Compass FastAPI backend. It retrieves role-authorized patient context, classifies only source-recorded priorities with deterministic code, and uses Vertex AI Gemini for bounded, evidence-grounded interpretation, cross-signal grouping, and contextual ordering. It does not diagnose, prescribe, modify treatment/device state, or make clinical decisions.

## Status

The Gemini-first implementation and synthetic test suite are present. No live Vertex AI call, production IAM, live database schema, or end-to-end deployment has been verified. This is not approved for clinical or production use. When Vertex is unavailable, the response is explicitly degraded; it does not claim model reasoning. Mock mode is clearly marked `test_only` and restricted to a local database outside production.

No approved clinical thresholds or escalation policy were supplied. H1 preserves source priorities and requires authorized human review.

## Documentation

- [H1_ARCHITECTURE.md](./H1_ARCHITECTURE.md) — components, Gemini reasoning, and execution flow
- [H1_BUSINESS_REQUIREMENTS.md](./H1_BUSINESS_REQUIREMENTS.md) — scope and guardrails
- [H1_DATABASE_MAPPING.md](./H1_DATABASE_MAPPING.md) — verified source contracts and verification limits
- [H1_API_CONTRACT.md](./H1_API_CONTRACT.md) — endpoints and response states
- [H1_SECURITY_ASSESSMENT.md](./H1_SECURITY_ASSESSMENT.md) — controls and residual risks
- [H1_TESTING_AND_VALIDATION.md](./H1_TESTING_AND_VALIDATION.md) — test commands and observed results
- [H1_DEPLOYMENT_GUIDE.md](./H1_DEPLOYMENT_GUIDE.md) — configuration and Reshma's Vertex handover
- [H1_INTEGRATION_GUIDE_FOR_RAMANATHAN.md](./H1_INTEGRATION_GUIDE_FOR_RAMANATHAN.md) — application integration
- [H1_HANDOVER_FOR_HARSH.md](./H1_HANDOVER_FOR_HARSH.md) — install, operate, and maintain
- [H1_KNOWN_LIMITATIONS.md](./H1_KNOWN_LIMITATIONS.md) — release blockers
- [H1_ACCEPTANCE_REPORT.md](./H1_ACCEPTANCE_REPORT.md) — implementation and validation status

## Test

From `backend`, run `python -m unittest discover -s tests -p "test_h1_agent.py" -v`. These tests use synthetic records and mocked provider/database boundaries. They do not prove live Vertex connectivity.

## Endpoints

- `POST /api/h1/assessments` — create and audit a single-patient assessment.
- `POST /api/h1/patients/{patient_id}/assessments/{assessment_id}/review` — record `reviewed` or `escalation_requested`; no clinical record is changed.

Both use existing bearer-session authentication and Nurse, Doctor, or Head Nurse capabilities. See [H1_API_CONTRACT.md](./H1_API_CONTRACT.md) for request/response details.
