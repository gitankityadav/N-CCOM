# H1 Security Assessment

## Controls implemented

- Existing Care Compass bearer-session validation; H1-specific `h1_assess` / `h1_review` grants only to Nurse, Doctor, and Head Nurse.
- Existing `table_read` policy is checked for patient and risk-register access. Optional therapy/device tables are queried only when authorized.
- Nurse patient scope is enforced in the patient lookup SQL using the assigned-nurse pointer or active assignment. Related queries occur only after a successful scoped lookup.
- Strict request models, parameterized read SQL, fixed query templates, patient-specific filtering, no client/model-supplied SQL or tools.
- H1 requires configured Vertex selection and uses the existing native `google-genai` Vertex client with ADC/runtime identity. It does not substitute an OpenAI key, Developer API, or OpenAI-compatible endpoint.
- Model context contains backend-generated factor refs/codes, domains, source priority labels, conflict refs, timestamp-availability flags, deterministic priority groups, and fixed missing-context codes. Patient IDs, names, source record IDs, and arbitrary source values/narrative are excluded.
- Strict structured JSON response schema and server-side validation reject unsupported reason codes/evidence refs, omitted or invented missing context, unsupported cross-domain synthesis, and any priority-tier override.
- The model cannot emit free-form explanation text: reviewed server templates render the accepted codes and evidence references. Deterministic source priorities cannot be overridden.
- No autonomous action or clinical data mutation. Human review remains mandatory.
- Logs contain operation outcome, assessment ID, mode/status, count, safe error code, or exception class only; no patient ID, evidence, prompt, or provider response.
- Assessment/review event is written transactionally to the established audit log. Review status is validated against an existing patient/assessment pair.
- Provider timeouts, bounded retries, safe error classification, explicit degraded results, and explicit mock labeling. No fake success or model explanation on provider failure.
- Mock mode is rejected in production and unless using an isolated local database.

## Residual risks and required review

- Live PostgreSQL metadata, role grants, constraints, and audit storage behavior remain unverified because the configured database did not respond.
- The repository has no H1-specific approved clinical thresholds, evidence-freshness rules, escalation policy, or formal clinical validation. H1 is not a clinical triage engine.
- `audit_log` records oversight events but does not retain full assessment evidence or current review state. A regulated persistent assessment workflow may need a separately approved schema.
- Vertex data-processing approval is required even for minimized clinical signal codes. Reshma must verify project/region, model access, ADC/runtime identity and minimum IAM grant; no live connectivity has been verified.
- Existing backend uses a shared DB connection role; the new H1 endpoints enforce application-role policy but DB-level per-user row security is not established by this change.
- Frontend controls are not added; clients must call the API and handle review requirements and degraded results explicitly.
- Mocked tests do not establish production credential, database, Vertex, or clinical safety.

## Release posture

Do not enable H1 for clinical operations until database mapping/permissions, Vertex data approval, policy ownership, clinical review workflow, and end-to-end staging tests are signed off.
