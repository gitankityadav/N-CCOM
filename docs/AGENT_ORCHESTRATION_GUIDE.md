# Agent orchestration guide

A workflow is an ordered list of agent steps, human decisions and record changes in `backend/app/command/workflows.py`. The engine runs until it needs a person, then stops and waits, for minutes or days.

## Rules the engine keeps

- **Real states only.** The timeline shows rows from `cc_agent_steps`: running, completed, degraded, awaiting approval, failed or rejected, with measured times. The browser never invents progress.
- **People decide.** Gemini cannot approve or change anything. A record change runs only after the gate’s role approves it.
- **Checked twice.** Before a change, the engine locks the records and checks that the replacement, technician or stock is still available.
- **All or nothing.** A change step runs in one database transaction. If it fails, nothing from it is saved.
- **One run per subject.** The database refuses a second live run for the same device, recall or session.
- **Restart safe.** If the service stops during a step, that run is marked as stopped on the next start and can be started again. Runs waiting for a person are unaffected.
- **Double click safe.** A decision is locked and can be made once.

## Device failure

Started by: Hospital Biomedical Engineer Manager, Clinical Care Nurse, Head Nurse

| # | Step | Type | Agent or approver |
|---|---|---|---|
| 1 | Receive and route the failure | agent | C1 |
| 2 | Identify the device | agent | M1 |
| 3 | Check condition and alarms | agent | M2 |
| 4 | Find the affected patient and facility | agent | H3 |
| 5 | Review recorded patient risk | agent | H1 |
| 6 | Score failure risk | agent | M4 |
| 7 | Find eligible replacements | agent | S3 |
| 8 | Find service options | agent | M5 |
| 9 | Prepare the recommendation | agent | H5 |
| 10 | Approve the repair and replacement plan | **human decision** | Hospital Biomedical Engineer Manager |
| 11 | Withdraw the device and open service | record change | engine (C2) |
| 12 | Confirm the replacement at the bedside (when needed) | **human decision** | Clinical Care Nurse or Head Nurse |
| 13 | Swap the device assignment (when needed) | record change | engine (C2) |
| 14 | Start tracking the service commitment | agent | M6 |
| 15 | Verify the audit record | agent | C6 |

## Device recall

Started by: Hospital Biomedical Engineer Manager, MedTech Vendor Service Manager

| # | Step | Type | Agent or approver |
|---|---|---|---|
| 1 | Receive and route the recall | agent | C1 |
| 2 | Match the recall to a device | agent | M3 |
| 3 | Identify the device | agent | M1 |
| 4 | Check the record labels | agent | S1 |
| 5 | Find the affected patient and facility | agent | H3 |
| 6 | Review recorded patient risk | agent | H1 |
| 7 | Find eligible replacements | agent | S3 |
| 8 | Find a technician | agent | M5 |
| 9 | Prepare the recommendation | agent | H5 |
| 10 | Approve the recall response | **human decision** | Hospital Biomedical Engineer Manager |
| 11 | Withdraw the device and record the recall | record change | engine (C2) |
| 12 | Confirm the replacement at the bedside (when needed) | **human decision** | Clinical Care Nurse or Head Nurse |
| 13 | Swap the device and quarantine the old one (when needed) | record change | engine (C2) |
| 14 | Start tracking the service commitment | agent | M6 |
| 15 | Verify the audit record | agent | C6 |

## Weather disruption

Started by: Logistics & Supply Chain Manager, Healthcare Command Lead, Patient Care Coordinator

| # | Step | Type | Agent or approver |
|---|---|---|---|
| 1 | Receive and route the disruption | agent | C1 |
| 2 | Retrieve and assess the weather | agent | S4 |
| 3 | Map the affected area | agent | S3 |
| 4 | Check shipments and alternative hubs | agent | S2 |
| 5 | Check affected home visits | agent | H2 |
| 6 | Prepare the response plan | agent | H5 |
| 7 | Approve the shipment plan | **human decision** | Logistics & Supply Chain Manager |
| 8 | Reroute shipments and raise the alert | record change | engine (C2) |
| 9 | Approve the home-visit plan (when needed) | **human decision** | Patient Care Coordinator |
| 10 | Update the affected visits (when needed) | record change | engine (C2) |
| 11 | Verify the audit record | agent | C6 |

## Missed therapy

Started by: Patient Care Coordinator, Head Nurse

| # | Step | Type | Agent or approver |
|---|---|---|---|
| 1 | Receive and route the missed session | agent | C1 |
| 2 | Review adherence | agent | H2 |
| 3 | Review recorded patient risk | agent | H1 |
| 4 | Check eligibility | agent | H4 |
| 5 | Match nurses | agent | H6 |
| 6 | Check location context | agent | S3 |
| 7 | Prepare the recovery plan | agent | H5 |
| 8 | Approve the recovery plan | **human decision** | Patient Care Coordinator |
| 9 | Book the session and open a case | record change | engine (C2) |
| 10 | Approve the change of nurse (when needed) | **human decision** | Head Nurse |
| 11 | Change the assigned nurse through H6 (when needed) | record change | engine (C2) |
| 12 | Verify the audit record | agent | C6 |

## Equipment request

Started by: Clinical Care Nurse, Head Nurse, Patient Care Coordinator

| # | Step | Type | Agent or approver |
|---|---|---|---|
| 1 | Receive and route the request | agent | C1 |
| 2 | Check the patient and duplicates | agent | H4 |
| 3 | Screen devices | agent | M2 |
| 4 | Prepare the recommendation | agent | H5 |
| 5 | Approve the allocation | **human decision** | Head Nurse or Hospital Biomedical Engineer Manager |
| 6 | Reserve and release the device | record change | engine (C2) |
| 7 | Confirm at the bedside | **human decision** | Clinical Care Nurse or Head Nurse |
| 8 | Link the device to the patient | record change | engine (C2) |
| 9 | Verify the audit record | agent | C6 |

## Gap radars and one tap

Rules find probable gaps in live records, 9 for care and 10 for devices. Each gap has a level. **Suggest** opens the request form for review. **One tap** starts the workflow directly. Both still need every human decision. “Stop all one-tap starts” returns every gap to Suggest.

## Try each workflow

See DEMO_LOGIN_CREDENTIALS.md for accounts. FINAL_IMPLEMENTATION_REPORT.md has a five-minute tour.

## Add a workflow

1. Write step functions that return `Out`.
2. Add the list to `DEFINITIONS` and a name to `NAMES`.
3. Add its start roles and gates to `shared/access-policy.json`.
4. Add a label to `FLOW` in `src/command/screens/workflows.jsx`.
5. Add a test that runs it to completion and one that rejects it.
