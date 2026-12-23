# Database architecture

PostgreSQL holds everything. The 27 original tables and their 92,737 synthetic rows are unchanged in structure, except that three `work_orders` columns (dispatch, completion, outcome) may now be empty, because an open order does not have them yet.

## Tables added

Migration `001` came with the handover. Migration `002` adds the command platform.

| Table | Purpose |
|---|---|
| `cc_workflow_runs` | One row per workflow, with state, position and saved context |
| `cc_agent_steps` | Every agent step, decision and record change, with evidence and time |
| `cc_approvals` | What was proposed, who may decide, who decided and why |
| `cc_model_calls` | Gemini calls: tokens, time, result |
| `cc_notifications` | Messages by role, or by nurse |
| `cc_gap_policies` | Suggest or one-tap level for each gap |
| `cc_requisitions` | Reorders with two approvals and receipt |
| `cc_ticket_evidence` | Four closure items for each work order |
| `cc_device_placement` | Current zone of a device that has moved |
| `cc_visit_decisions` | Weather decisions for home visits |
| `cc_handover_notes` | Shift notes and who read them |
| `cc_revoked_sessions` | Sessions ended by signing out |
| `cc_schema_migrations` | Migrations that were applied |

## Rules in the database

- A partial unique index allows one live run per workflow and subject.
- Check constraints limit every state column to known values.
- The application account cannot create databases or roles and is not a superuser.

## Problems found in the supplied data

| Finding | What the application does |
|---|---|
| Hospital coordinates do not match their cities | Shows hospitals at the city centre and says so |
| Technician coordinates are placeholders between 0 and 1 | Estimates distance from the regional hub |
| Records end in November 2026 | Adds a small set of current records marked `DEMO` |
| All 102 original work orders are closed | Same |
| Some devices are still linked to discharged patients | Lists them as a gap |
| One recall names a different model from the device record | Matches by device id and flags the label |

## Demonstration records

On start, the API tops up current sessions, shipments, tickets, one recall and one device link for hospital HOSP0034. They carry `scenario_id='DEMO'`. Nothing in the original dataset is edited. The administrator can add more under System health.
