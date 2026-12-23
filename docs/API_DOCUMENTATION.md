# API reference

Generated from the running application. While `NODE_ENV` is not `production`, http://127.0.0.1:8000/docs shows the same list with request and response shapes.

- Base address: `http://127.0.0.1:8000`
- Sign in: `POST /api/auth/login` with `{"login":"…","password":"…"}` returns `access_token`. Send it as `Authorization: Bearer <token>`.
- Errors: `{"detail":{"error":"…"}}` or `{"detail":"…"}`. 401 no session, 403 not allowed, 404 not found or out of scope, 409 conflict with the current state, 413 too large, 422 invalid input, 429 too many attempts.
- Unknown body fields are refused on command-platform routes.

## Command platform

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/command/agents` | List Agents |
| GET | `/api/command/agents/activity` | Agent Activity |
| POST | `/api/command/agents/{agent_id}/run` | Run Agent |
| GET | `/api/command/analytics` | Analytics |
| GET | `/api/command/approvals` | Approvals |
| POST | `/api/command/approvals/{approval_id}/decide` | Decide |
| POST | `/api/command/ask` | Ask |
| GET | `/api/command/audit` | Audit Trail |
| GET | `/api/command/audit/export` | Audit Export |
| POST | `/api/command/care-plans/{episode_id}` | Update Plan |
| GET | `/api/command/compliance` | Compliance |
| GET | `/api/command/devices` | List Devices |
| POST | `/api/command/devices/{device_id}/move` | Move Device |
| GET | `/api/command/escalations` | Escalations |
| GET | `/api/command/forecast` | Forecast |
| POST | `/api/command/gaps/{code}/level` | Set Gap Level |
| GET | `/api/command/gaps/{domain}` | Get Gaps |
| GET | `/api/command/handover` | Handover |
| POST | `/api/command/handover` | Add Note |
| POST | `/api/command/handover/{note_id}/acknowledge` | Ack Note |
| GET | `/api/command/home` | Home |
| GET | `/api/command/hospitals` | Hospitals |
| POST | `/api/command/interventions/{case_id}/status` | Intervention Status |
| GET | `/api/command/me` | Me |
| GET | `/api/command/notifications` | Notifications |
| POST | `/api/command/notifications/read` | Read Notifications |
| GET | `/api/command/nurse-match/{patient_id}` | Nurse Match |
| GET | `/api/command/patients` | Patients |
| GET | `/api/command/patients/{patient_id}` | Patient |
| GET | `/api/command/procurement` | Procurement |
| POST | `/api/command/procurement/scan` | Procurement Scan |
| GET | `/api/command/pulse` | Pulse |
| GET | `/api/command/recalls` | Recalls |
| GET | `/api/command/region` | Region |
| POST | `/api/command/requisitions/{rid}/{action}` | Requisition |
| POST | `/api/command/risks/{risk_id}/monitor` | Accept Risk |
| POST | `/api/command/sessions/{session_id}/status` | Session Status |
| GET | `/api/command/shipments` | Shipments |
| GET | `/api/command/shipments/{shipment_id}` | Shipment |
| POST | `/api/command/shipments/{shipment_id}/status` | Shipment Status |
| GET | `/api/command/supply` | Supply |
| POST | `/api/command/tickets` | Create Ticket |
| POST | `/api/command/tickets/{ticket_id}/accept` | Accept Ticket |
| POST | `/api/command/tickets/{ticket_id}/begin` | Start Ticket |
| POST | `/api/command/tickets/{ticket_id}/close` | Close Ticket |
| POST | `/api/command/tickets/{ticket_id}/evidence` | Add Evidence |
| POST | `/api/command/tickets/{ticket_id}/schedule` | Schedule Ticket |
| GET | `/api/command/tickets/{ticket_id}/technicians` | Ticket Technicians |
| GET | `/api/command/visits` | Visits |
| POST | `/api/command/visits/{session_id}/decision` | Visit Decision |
| GET | `/api/command/weather` | Weather View |
| POST | `/api/command/whatif` | Whatif |
| GET | `/api/command/work-orders` | Work Orders |
| GET | `/api/command/workflows` | List Workflows |
| GET | `/api/command/workflows/{run_id}` | Get Workflow |
| POST | `/api/command/workflows/{workflow}/start` | Start Workflow |
| GET | `/api/command/workforce` | Workforce |

## Administration

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/command/admin/ai-check` | Ai Check |
| POST | `/api/command/admin/demo-window` | Demo Window |
| GET | `/api/command/admin/errors` | Errors |
| GET | `/api/command/admin/health` | Health |
| GET | `/api/command/admin/runs` | Runs |
| GET | `/api/command/admin/security` | Security |
| GET | `/api/command/admin/users` | Users |
| POST | `/api/command/admin/users/{login}/{action}` | Change User |

## Original application

| Method | Path | Purpose |
|---|---|---|
| GET | `/` | Root |
| GET | `/api/agent-health` | Agent Health |
| POST | `/api/auth/login` | Login |
| POST | `/api/auth/logout` | Logout |
| GET | `/api/automation/events` | List Events |
| POST | `/api/automation/events/{event_id}/acknowledge` | Acknowledge Event |
| POST | `/api/automation/run` | Run Now |
| GET | `/api/automation/status` | Automation Status |
| GET | `/api/data/{table}` | Get Table Data |
| POST | `/api/data/{table}` | Create Record |
| PATCH | `/api/data/{table}/{record_id}` | Update Record |
| GET | `/api/device/messages` | List Device Messages |
| POST | `/api/device/messages` | Create Device Message |
| PATCH | `/api/device/messages/{message_id}/acknowledge` | Acknowledge Device Message |
| POST | `/api/h1/assessments` | Create Assessment |
| POST | `/api/h1/patients/{patient_id}/assessments/{assessment_id}/review` | Record Review |
| POST | `/api/h6/explain` | Explain Recommendations |
| GET | `/api/h6/recommendations` | Recommendations |
| POST | `/api/h6/recommendations/{patient_id}/approve` | Approve Recommendation |
| POST | `/api/h6/recommendations/{patient_id}/reject` | Reject Recommendation |
| GET | `/api/h6/specialties` | Specialties |
| GET | `/api/health` | Health |
| GET | `/api/iot/config` | Get Iot Configuration |
| POST | `/api/iot/qr-token` | Create Iot Qr Token |
| POST | `/api/iot/simulator-token` | Create Patient Simulator Token |
| POST | `/api/iot/trigger` | Trigger Iot Alert |
| POST | `/api/logistics/shipments/{shipment_id}/transition` | Transition Logistics Shipment |
| GET | `/api/nurse-leave` | List Nurse Leave Requests |
| POST | `/api/nurse-leave` | Create Nurse Leave Request |
| PATCH | `/api/nurse-leave/{request_id}/decision` | Decide Nurse Leave Request |
| GET | `/api/sarah/agents/{agent_code}` | Get Agent Workspace |
| POST | `/api/sarah/copilot/chat` | Chat |
| GET | `/api/scenarios` | List Scenarios |
| GET | `/api/scenarios/{scenario_id}` | Get Scenario |
| POST | `/api/scenarios/{scenario_id}/execute` | Execute Scenario |
| GET | `/api/summary` | Get Summary |
| GET | `/api/tables` | Get Tables |
