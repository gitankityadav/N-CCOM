# H1 Business Requirements

## Problem and intended user

Authorized Care Compass nurses, doctors, and head nurses need a traceable view of existing patient risk-register entries and supported treatment/device operational signals to prioritize human review.

## Functional requirements

- Retrieve verified, policy-authorized records for one patient.
- Display source-linked risk-register severity, patient-recorded acuity, missed/past-due therapy sessions, and active assigned-device alarms where existing role policy permits.
- Apply deterministic priority only to explicit source-recorded `CRITICAL`, `HIGH`, `MODERATE`, and `LOW` labels. Conflicts and unsupported labels remain `unspecified`.
- Include source table, record ID, field/value, available timestamp, data-quality status, and mandatory human-review status per factor.
- Report unavailable sources, missing values, conflicting severity records, and absence-of-data limitations explicitly.
- Persist an H1 assessment event and allow a clinician to record reviewed/escalation requested.
- In Vertex mode, use Gemini for structured interpretation of known signal codes, evidence-referenced cross-signal grouping, missing-context reporting, and contextual ordering within deterministic priority tiers. Server-generated explanations are limited to reviewed templates.
- In local mock mode, use a clearly identified test-only mock; never label mock output as Gemini.
- If Vertex configuration, credentials, or inference are unavailable, return an explicit degraded deterministic-only assessment without an AI explanation.

## Non-functional and safety requirements

- No diagnosis, prescription, treatment/device modification, or autonomous clinical decision.
- Do not infer clinical thresholds, missed-therapy impact, or device severity.
- Require existing signed-session authentication, server-side role capability, and nurse assignment scope.
- Minimize model context; do not send patient IDs, names, source record IDs, or arbitrary source narrative/values.
- Validate all model codes and evidence references against server-generated evidence; model order cannot override deterministic priority.
- Fail safely and audit assessments; ordinary logs must not contain patient identifiers or evidence values.
- Use synthetic data for tests.

## Explicitly out of scope

No frontend screen, automatic notification, medication/treatment action, model-authored free-form clinical narrative, H2–H6 modification, patient-supply/logistics linkage, or new clinical policy is included. Patient-level logistics cannot be safely joined from the inspected source contracts and is reported as unavailable.

## Policy configuration dependency

The project has no approved H1-specific clinical threshold/policy configuration. H1 therefore treats existing severity and acuity categories as source facts, not as newly calculated clinical scores. An authorized clinical governance owner must approve any future thresholds before implementation.
