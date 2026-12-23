# H1 Architecture

## Boundaries

H1 lives under `backend/app/h1`; it is not Sarah or an H2–H6 implementation. FastAPI is an adapter around provider-independent retrieval and deterministic classification. The H1 route uses the shared native `google-genai` Vertex AI adapter; it does not use OpenAI-compatible endpoints or an OpenAI key. Shared integration points are router registration in `app/main.py`, H1 grants in `shared/access-policy.json`, centralized settings in `app/config.py`, and `app/gemini_provider.py`.

## Execution and decision flow

1. The endpoint validates a strict one-patient request and the existing signed bearer token, then checks H1 capability and table-read policy.
2. Read-only SQL retrieves only allowed patient, risk-register, therapy, and patient-assigned device-alarm fields. Nurse patient lookup is assignment-scoped.
3. Deterministic code builds evidence-backed factors, source-label priorities, conflicts, timestamps/data-quality warnings, and fixed missing-context codes. It does not infer a clinical threshold.
4. With `CARECOMPASS_H1_MODE=vertex`, complete shared Gemini/Vertex settings, and runtime credentials, H1 makes one bounded Vertex request. The minimized prompt contains backend-generated factor references/codes, domains, source priorities, conflict references, timestamp-availability flags, missing-context codes, and deterministic priority groups—not patient IDs, source IDs, names, or free-text source values.
5. Gemini returns structured factor interpretations, cross-domain signal groupings, missing-context codes, and a contextual factor order. Pydantic and H1 validators reject unsupported reason codes/references, omitted or invented context, unsupported synthesis, and any order that crosses deterministic priority tiers. Explanations are rendered from server-controlled text templates; the model cannot return free-form clinical claims.
6. Only a validated Vertex result is reported as `vertex_ai` / `available` / `complete`. Missing configuration or provider failure produces a deterministic-only `vertex_unavailable` / `not_configured|unavailable` / `degraded` response with a safe error code and no model explanation.
7. `CARECOMPASS_H1_MODE=mock` uses a local deterministic mock, is reported as `mock` / `mock_mode` / `test_only`, and never calls Vertex. Settings reject mock mode outside an isolated local database or in production.
8. The result and minimal audit event commit together. Retrieval or audit failures fail the endpoint rather than return unaudited success. An authorized clinician may append a review/escalation event; no care data is modified.

## Modules

- `schemas.py`: strict API contracts, evidence types, closed model-output schema.
- `context.py`: patient authorization, fixed bounded SQL projections, optional-source availability, assessment lookup.
- `classification.py`: deterministic factor generation, source-priority mapping, conflict detection, and limitations.
- `llm.py`: minimized prompt, provider-mode reasoning, response validation, and server-rendered explanations.
- `audit.py`: structured H1 audit writes to the existing audit table.
- `api.py`: authorization, transaction boundaries, Vertex/mock dispatch, degraded statuses, and sanitized logs.
- `../gemini_provider.py`: native `google-genai` Vertex client via ADC, structured JSON, bounded timeout/retry, safe errors, and closure.
- `../../tests/test_h1_agent.py`: synthetic classification, access, API-mode, model-schema, failure, and oversight tests.

## Runtime bounds and safety

There are no model-callable tools, no autonomous loop, no bulk assessment, and no model-originated SQL. H1 makes at most one Vertex request per assessment, bounded to 30 seconds and at most one transient retry. Context factors are limited to 50. Retry, schema validation, evidence allowlists, deterministic-priority checks, audit, and mandatory human review are enforced in code.

## Engineering controls

The code implements the 15 requested areas: defined human-review problem; minimized role-scoped context; constrained prompt/output; independent architecture; bounded one-call execution; fixed SQL and shared provider interfaces; schema/test harness; review/escalation audit; synthetic evaluation; auth/minimization/injection resistance; sanitized operational logs; centralized deployment settings/ADC; reusable classification/provider boundaries; audit provenance; and regression tests/policy gates for improvement. These controls do not establish clinical validity or production readiness.

## Sarah integration

H1 is independently registered and does not call or alter Sarah. Any future Sarah tool should be a narrow wrapper preserving H1 authorization, deterministic results, provider/degraded status, and mandatory human review; it must not expose unbounded tools or model control.
