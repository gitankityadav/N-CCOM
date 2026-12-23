# H1 Database Mapping

## Evidence basis and limitation

The repository’s local PostgreSQL service could not be reached during implementation (pool initialization timed out); the available virtualenv also referenced a missing Python 3.12 executable. Therefore this mapping is based on existing backend SQL contracts and shared access policy, not a live `information_schema` query. The database archive was not restored. Run the deployment verification steps against the intended database before release.

## Read-only source projections

| Table | H1 fields | Purpose | Existing-source evidence |
|---|---|---|---|
| `patients` | `patient_id`, `acuity_level`, `risk_score`, `discharge_status`; optional JSON timestamp keys `updated_at` / `updated_datetime_utc` | Patient identity, recorded acuity and score limitation; reject inactive patients | H6 recommendation query already selects patient ID, acuity, risk score, discharge status |
| `risk_register` | `risk_id`, `patient_id`, `risk_type`, `severity`, `status`; timestamp keys read with JSON extraction (`event_datetime_utc`, `created_at`, `updated_at`) | Existing risk entries, source severity, conflict check | H6 and Sarah queries use these fields; shared policy includes role read scopes |
| `therapy_sessions` | `session_id`, `patient_id`, `scheduled_datetime_utc`, `session_status` | Recorded missed sessions and active sessions scheduled before assessment time | H6 and automation queries use these fields; SCN2 documents missed therapy |
| `device_patient_assignment` | `patient_id`, `device_id`, `active_status` | Link alarm rows only to currently assigned patient devices | H6 recommendation query joins on device ID and active patient assignment |
| `device_alarms` | `alarm_id`, `device_id`, `alarm_type`, `severity`, `status`, `triggered_datetime_utc` | Active assigned-device alarm evidence | H6 and Sarah queries use these fields |
| `audit_log` | `audit_id`, `event_datetime_utc`, `entity_type`, `entity_id`, `action`, `previous_value`, `new_value`, `performed_by`, `scenario_id` | Assessment provenance and review events | Existing H6 audit insertion uses the same columns |

`medical_devices` is not queried by H1 at this stage: an alarm and active patient-device assignment provide the supported patient-specific signal, while device status interpretation is not governed by H1 policy. All H1 source reads are `SELECT` statements with bound parameters; model-output does not construct SQL.

## Nurse data isolation

The patient lookup is restricted by `(patients.assigned_nurse_id = nurseId) OR EXISTS(active nurse_patient_assignment for nurseId)`. Related patient-linked reads are issued only after that lookup succeeds and use the exact patient ID.

## Optional source availability

Therapy and device data are read only if the role policy grants their tables. If a table is not visible to the role, H1 emits an availability warning. Required patient and risk-register access is denied if the role cannot read either dataset. No patient-supply or shipment table is queried: the documented SCN1 supply/shipment relationships do not prove a direct clinical risk mapping suitable for H1.

## Audit storage

H1 stores only assessment ID, factor count, mode, action, actor identity, patient entity ID and review status/timestamp in the established audit table. It does not persist the complete returned report or copied evidence. Assessment and review writes share a transaction; an audit failure fails the endpoint.

## Release check

Inspect actual table/column metadata and DB grants in the deployment database, execute both endpoints using synthetic records, confirm audit column types and verify that the application DB role can insert audit events. No patient records should be copied to test fixtures.
