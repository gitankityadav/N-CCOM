# H1 Handover for Harsh

## Install

Use the project's supported Python version and backend virtual environment. From repository root:

```powershell
Set-Location backend
python -m pip install -r requirements-dev.txt
```

The shared dependency is `google-genai` in `backend/requirements.txt`. Keep credentials in the existing root `.env` for development or the deployment platform's identity/secret configuration; never commit secrets.

## Configure and operate

H1 uses existing centralized settings; see [H1_DEPLOYMENT_GUIDE.md](./H1_DEPLOYMENT_GUIDE.md). Production is intended to run with `CARECOMPASS_H1_MODE=vertex`, Gemini enabled, Vertex selected, and configured project, region, model, and ADC/runtime identity. Missing configuration or inference results in an explicit degraded deterministic-only response, never a fake Gemini success.

For local synthetic tests only, use `CARECOMPASS_H1_MODE=mock` with an isolated local database outside production. It is returned as `mock_mode` / `test_only` and does not call Vertex. The application rejects mock mode in production or with a non-local database.

- Assessment is synchronous, single-patient, read-only, and bounded to one Vertex call.
- Response factors contain links to existing source rows and require human review.
- Only Nurse, Doctor, and Head Nurse can assess/review; patient table access and Nurse assignment scope are checked server-side.
- Review actions append audit rows and do not close risk records or change care.
- Logs contain assessment correlation, mode/status, count, safe provider error code, or exception class—not patient facts.
- A provider failure returns a degraded response without model explanation; DB retrieval/audit failures return a service error. Do not synthesize a positive/empty assessment response.

## Test

```powershell
Set-Location backend
python -m unittest discover -s tests -p "test_h1_agent.py" -v
python -m unittest discover -s tests -v
```

Focused H1 tests use synthetic fixtures and mocked provider/DB interactions. They do not prove live Vertex or DB connectivity. See [H1_TESTING_AND_VALIDATION.md](./H1_TESTING_AND_VALIDATION.md) for latest results.

## Reshma's Vertex responsibilities

Reshma must choose and configure the approved Google Cloud project, Vertex region, and model, enable Vertex AI, configure ADC for local staging and the Cloud Run runtime identity, grant the minimum invocation permission (`aiplatform.endpoints.predict`, with exact role/binding verified for the selected project), and perform an authenticated synthetic end-to-end call. No project, region, runtime identity, IAM binding, or live Vertex result is known or claimed here. Do not deploy until the [deployment release checks](./H1_DEPLOYMENT_GUIDE.md) and approvals pass.

## Maintain

Changes to source fields require a live schema check, narrow projection update, synthetic fixtures, and updated mapping. New clinical severity rules require prior written clinical policy approval, owner/version metadata, deterministic tests, and governance sign-off. Any increase in model context requires security/privacy review. Keep H1 independent from H2–H6; do not add H1 to Sarah tools without a bounded, reviewed interface.

## Current release blockers

Live DB metadata and writes, full backend regression, live Vertex configuration/data approval, a formal review workflow, and clinical policy validation remain outstanding. See the acceptance report and known limitations.
