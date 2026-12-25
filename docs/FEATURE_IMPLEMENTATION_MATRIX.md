# Feature implementation matrix

Statuses are the ones you defined. “Verified” means an automated test used the feature against the real API and database on Linux. It does not cover Windows, which is listed separately.

Evidence: **B** browser test, **A** API or backend test, **S** security probe, **R** screen opened with real data and checked for errors.

## Platform

| Feature | Status | Evidence |
|---|---|---|
| One application, one sign-in page, no CARE/DEVICE switch | Fully implemented and verified | B, frontend test |
| Persona dashboards, menus and records | Fully implemented and verified | B, A, S |
| Six persona accounts and an administrator | Fully implemented and verified | B |
| Hashed passwords, rotation, disable, reset | Fully implemented and verified | B, A; rotation by command run |
| Notifications and decision count | Fully implemented and verified | A, R |
| Light design, dark option, phone layout | Implemented but not fully verified | Light and phone: B. Dark theme: four screens looked at |
| Original interface as Classic view | Fully implemented and verified | B for opening and return; original tests |
| Windows start, check and stop | Implemented but not fully verified | Verified on Linux only |

## CARE

| Feature | Status | Evidence |
|---|---|---|
| Patient list, record, sessions, risks, supplies | Fully implemented and verified | B, A |
| Care plan level and follow-up booking | Fully implemented and verified | B, A |
| Risk assessment (H1) | Implemented but awaiting external credentials | Rules: A. Gemini part: stand-in |
| Nurse matching and change of nurse (H6) | Fully implemented and verified | B, A |
| Missed therapy workflow | Fully implemented and verified | B, A |
| Home visits, weather advice and decisions | Fully implemented and verified | B with demo weather |
| Field nurse phone | Implemented but not fully verified | R; same actions as tested sessions |
| My shift, handover | Fully implemented and verified | B, A |
| Workforce | Fully implemented and verified | A, R |
| Care gap radar | Fully implemented and verified | A, R |
| AR bedside | Partially implemented | Scan by list or code: B. Camera not tested; no spatial tracking |

## DEVICE

| Feature | Status | Evidence |
|---|---|---|
| Inventory, health, readiness, failure risk | Fully implemented and verified | B, A |
| Live telemetry feed | Not implemented | Needs a device gateway. Recorded readings are shown |
| Device failure workflow | Fully implemented and verified | B, A |
| Device recall workflow and quarantine | Fully implemented and verified | B, A |
| Equipment request and allocation | Fully implemented and verified | B, A |
| Preventive maintenance | Fully implemented and verified | B |
| Work orders with four evidence items | Fully implemented and verified | B, A |
| Vendor service and firmware campaign view | Fully implemented and verified | B, R |
| Device tracker and moves | Fully implemented and verified | B |
| Device gap radar | Fully implemented and verified | B, A |
| Forecast | Fully implemented and verified | A, R; rules, not a trained model |

## Supply and disruption

| Feature | Status | Evidence |
|---|---|---|
| Stock by hub, shipments, alternatives | Fully implemented and verified | A, R |
| Weather disruption workflow and rerouting | Fully implemented and verified | B, A with demo weather |
| Procurement with two approvals | Fully implemented and verified | B, A |
| Sending orders to suppliers | Not implemented | Needs supplier systems |

## Agents and Gemini

| Feature | Status | Evidence |
|---|---|---|
| 24 agents, rules and evidence | Fully implemented and verified | A for each agent |
| Gemini explanations | Implemented but awaiting external credentials | Real SDK against a stand-in |
| Vertex AI connection | Implemented but awaiting external credentials | Settings and readiness check only |
| Five workflows with human decisions | Fully implemented and verified | B, A |
| Agent swarm, atlas, activity timeline | Fully implemented and verified | B |
| Copilot (formerly Ask Care Compass): floating icon and Copilot screen | Fully implemented and verified | B, A. Gemini tool use checked live on Windows for all seven roles that have it |
| Sarah: coordinator for the care agents H1 to H6, floating icon | Fully implemented and verified | B, A. Each agent, a full H1 to H6 review, the H2 handoff and the approval offer checked live with Gemini on Windows |
| Clinical Documentation agent | Not implemented | Future scope in the simulation |

## Maps and insight

| Feature | Status | Evidence |
|---|---|---|
| Floor plan, campus, geofence alerts | Fully implemented and verified | R, A |
| Region map with hospitals, hubs, deliveries, homes | Implemented but not fully verified | Positions: R. Map images blocked in the test network |
| 3D digital twin | Fully implemented and verified | R; schematic model |
| Weather intelligence | Implemented but not fully verified | Demo presets: B. Live service blocked in the test network |
| What-if simulator, analytics | Fully implemented and verified | B, A |
| Scenarios SCN1–SCN4, and SCN5 | Fully implemented and verified | B, scenario checks |

## Governance

| Feature | Status | Evidence |
|---|---|---|
| Audit trail and export | Fully implemented and verified | B, A |
| Compliance checks | Fully implemented and verified | A, R |
| Escalations and risk monitoring | Fully implemented and verified | B |
| System health, agent executions, users, security | Fully implemented and verified | B, S |
| Single sign-on and multi-factor sign-in | Not implemented | Needs your identity provider |
| Production deployment | Blocked | Needs your approval and environment |
