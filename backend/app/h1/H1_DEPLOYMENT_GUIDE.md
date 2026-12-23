# H1 Deployment Guide

H1 runs inside the existing FastAPI service; there is no separate server or H1 database migration. Do not deploy from this work without release and clinical/security review.

## Centralized configuration

Use the existing root `.env` for development and platform environment/secret management for deployment:

- `CARECOMPASS_H1_MODE=vertex` selects H1's intended production reasoning path. It is the application default.
- `CARECOMPASS_ENABLE_GEMINI=true` enables the shared Gemini feature gate.
- `GOOGLE_GENAI_USE_VERTEXAI=true` forces the Vertex backend; H1 refuses the Developer API path.
- `GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_LOCATION`, and `GEMINI_MODEL` must be set by the infrastructure owner to approved values.
- Existing `NODE_ENV`, `CARECOMPASS_LOCAL_DATABASE_ONLY`, database, bearer-session, and TLS configuration remain authoritative.

These are existing centralized backend settings; do not introduce a second H1 environment system or put credentials in frontend `VITE_*` variables. `backend/requirements.txt` declares `google-genai`; no OpenAI-compatible provider or OpenAI key is used by H1.

## Local test mode

Set `CARECOMPASS_H1_MODE=mock` only on a development host using an isolated local database, outside production. `Settings` rejects mock mode in production or with a non-local database. The response is explicitly `mode=mock`, `provider_status=mock_mode`, and `agent_status=test_only`. This path never invokes the Vertex client and is not Gemini reasoning.

With `CARECOMPASS_H1_MODE=vertex`, missing Gemini/Vertex settings return `vertex_unavailable` / `not_configured`; missing ADC or provider failures return `vertex_unavailable` / `unavailable` with a safe error code. Both cases retain deterministic factors and omit model reasoning. No successful Gemini status is reported unless a valid Vertex response passes H1 validation.

## Reshma's Vertex AI handover

Reshma owns the infrastructure values and live verification; none are supplied or claimed here:

1. Select the approved Google Cloud **project ID**, **Vertex AI region/location**, and **Gemini model name** for this workload; populate the existing variables above. Do not copy sample values from local tests.
2. Enable the Vertex AI API in that project and configure the intended runtime identity (Cloud Run service account in deployment; ADC identity for an approved local test).
3. Grant that identity the minimum required permission to invoke the selected Vertex publisher model. The required prediction permission is `aiplatform.endpoints.predict`; Reshma must verify the exact IAM role/binding, model access, organization policies, and any quota-project permission against the chosen project and runtime before release. Do not create or distribute a long-lived service-account key.
4. Confirm the selected model and region support the native `generateContent` structured JSON request used by `google-genai`; confirm quota, timeout/retry behavior, data-processing approval, and logging/retention policy.
5. In a staging environment with synthetic records, make an authenticated H1 assessment. Verify a real provider call through platform-side request evidence and response values `mode=vertex_ai`, `provider_status=available`, `agent_status=complete`; verify safe failure results for denied credentials, exhausted quota, timeout, invalid response, and HTTP 503.
6. Confirm the model payload contains only backend-generated codes/references and no patient ID, source row ID, name, or arbitrary clinical narrative. Obtain clinical, privacy, security, database, and release approvals.

The project ID, region, model, principal, IAM binding, and live connectivity remain **unverified** until Reshma completes these steps.

## Release checks

1. Restore the supported Python environment and install `backend/requirements-dev.txt`.
2. Confirm database tables, columns, timestamp semantics, privileges, and audit data types in the target database.
3. Run focused H1 tests, full backend regression, and a synthetic database integration test.
4. Complete Reshma's Vertex configuration and live synthetic call verification.
5. Confirm authorized roles and nurse patient isolation using real staging tokens and synthetic DB rows.
6. Exercise assessment and human-review event persistence and failure handling.
7. Obtain clinical governance approval for signal interpretation, thresholds, stale-data handling, and escalation workflow.
8. Monitor only sanitized operational metrics; configure platform retention/access controls for audit records.

No deployment or live Vertex verification was performed for this change.
