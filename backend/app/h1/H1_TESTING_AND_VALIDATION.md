# H1 Testing and Validation

## Synthetic test coverage

`backend/tests/test_h1_agent.py` covers:

- Deterministic source-label priorities, conflicts, therapy/device signals, malformed/missing values, and timestamps.
- Nurse assignment scope and no follow-up reads for unassigned patients.
- Authentication, invalid request shape, role denial before DB access, review authorization, and audit behavior.
- Vertex-mode API dispatch and provider invocation through a mocked `google-genai` SDK client.
- Explicit mock/test-only mode, production rejection of mock mode, missing Vertex configuration, and provider timeout/503 degradation.
- Native Vertex structured JSON schema construction against the installed Google SDK.
- Invalid model output, invented reason codes/evidence references, missing context, unsupported synthesis, and deterministic priority override rejection.
- Prompt minimization and evidence-linked rendered explanations.

All fixtures are synthetic. Database calls and the Google SDK transport are mocked. No test in this suite contacts Vertex AI or uses patient records.

## Commands

From `backend`:

```powershell
python -m unittest discover -s tests -p "test_h1_agent.py" -v
python -m unittest discover -s tests -v
```

The focused API test demonstrates that H1 invokes the configured Vertex reasoning function; a separate fake SDK client verifies that the shared adapter constructs and calls the native Google SDK request. These are mocked verifications, not live model calls.

## Observed results for the current Gemini-first changes

- Focused H1 suite: **26 tests passed** on Python 3.15 after adding mode dispatch, explicit production mock rejection, native structured-schema construction, and degraded failure cases.
- The test client emits a Starlette/httpx deprecation warning; it is not an H1 failure.
- Live Vertex AI: **not run**. Project, region, runtime identity, ADC credentials, quota, and data-processing approval require Reshma's infrastructure handover.
- Live PostgreSQL schema query and persistence: **not verified**; the configured local DB pool timed out in prior validation.
- Full backend regression and frontend tests: see the final acceptance report for the latest run and environment limitations.

## Required live checks before release

With synthetic DB rows and approved staging credentials, verify an actual authenticated Vertex request and successful H1 response, then verify permission-denied, quota, timeout, HTTP 503, invalid structured response, DB failure, and audit failure behavior. Confirm the DB role and patient assignment scope. Do not count mocks as live connectivity or clinical validation.

Synthetic software tests do not establish clinical validity, sensitivity, specificity, safe escalation thresholds, or fitness for clinical use. Clinical governance must supply approved policies and scenarios before clinical evaluation.
