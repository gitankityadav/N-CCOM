# Personas and access

Generated from `shared/access-policy.json`, which the API enforces and the menu reads. There is one sign-in page. After sign-in the role decides the dashboard, menu, records and agents. There is no CARE/DEVICE switch.

| Persona | System role | Home | Records | Screens | Agents |
|---|---|---|---|---|---|
| Patient Care Coordinator | Patient Care Coordinator | `coordination` | one hospital | 13 | 14 |
| Clinical Care Nurse | Nurse | `my-shift` | own patients | 13 | 10 |
| Healthcare Command Lead | Healthcare Command Lead | `network` | all hospitals, no patient names | 18 | 13 |
| Hospital Biomedical Engineer Manager | Biomedical Engineer Manager | `asset-health` | one hospital | 17 | 13 |
| MedTech Vendor Service Manager | Vendor Service Manager | `service` | all hospitals, no patient names | 13 | 10 |
| Logistics & Supply Chain Manager | Logistics Manager | `supply` | all hospitals, no patient names | 16 | 9 |
| Head Nurse | Head Nurse | `command-center` | one hospital | 21 | 15 |
| Administrator | Administrator | `admin` | all hospitals, no patient names | 12 | 7 |

The six personas you asked for, plus an administrator, are the first six and the last row. **Head Nurse** is kept from the original application, because it owns nurse-change and H6 approvals. The original Doctor, Technician, Auditor, Clinical Dispatcher and IoT Device Operator roles still exist in the policy and open the classic interface, but no account is provisioned for them.

## Who may start a workflow

| Workflow | Roles |
|---|---|
| Device failure | Hospital Biomedical Engineer Manager, Clinical Care Nurse, Head Nurse |
| Weather disruption | Logistics & Supply Chain Manager, Healthcare Command Lead, Patient Care Coordinator |
| Missed therapy | Patient Care Coordinator, Head Nurse |
| Device recall | Hospital Biomedical Engineer Manager, MedTech Vendor Service Manager |
| Equipment request | Clinical Care Nurse, Head Nurse, Patient Care Coordinator |

## Who may approve

| Decision | Roles |
|---|---|
| biomed device plan | Hospital Biomedical Engineer Manager |
| biomed recall plan | Hospital Biomedical Engineer Manager |
| nurse bedside | Clinical Care Nurse, Head Nurse |
| logistics reroute | Logistics & Supply Chain Manager |
| coordinator visits | Patient Care Coordinator |
| coordinator therapy | Patient Care Coordinator |
| head nurse assignment | Head Nurse |
| equipment allocation | Head Nurse, Hospital Biomedical Engineer Manager |
| requisition need | Logistics & Supply Chain Manager, Hospital Biomedical Engineer Manager |
| requisition order | Logistics & Supply Chain Manager, Healthcare Command Lead |

## Other actions

| Action | Roles |
|---|---|
| work order schedule | MedTech Vendor Service Manager, Hospital Biomedical Engineer Manager |
| work order progress | MedTech Vendor Service Manager, Hospital Biomedical Engineer Manager |
| work order verify | Hospital Biomedical Engineer Manager |
| work order create | Hospital Biomedical Engineer Manager |
| gap policy | Head Nurse, Patient Care Coordinator, Hospital Biomedical Engineer Manager, Healthcare Command Lead |
| visit update | Patient Care Coordinator, Clinical Care Nurse, Head Nurse |
| handover write | Clinical Care Nurse, Head Nurse |
| care plan update | Patient Care Coordinator, Head Nurse |
| requisition scan | Logistics & Supply Chain Manager, Hospital Biomedical Engineer Manager |
| requisition receive | Logistics & Supply Chain Manager |
| shipment update | Logistics & Supply Chain Manager |
| risk accept | Healthcare Command Lead |
| preposition | Logistics & Supply Chain Manager, Hospital Biomedical Engineer Manager |

## Screens by role

- **Patient Care Coordinator:** `coordination`, `visits`, `care-plans`, `field-phone`, `care-gaps`, `workflows`, `audit`, `ask`, `swarm`, `twin3d`, `weather`, `gis`, `atlas`
- **Clinical Care Nurse:** `my-shift`, `patients`, `tracker`, `handover`, `ar`, `workflows`, `audit`, `ask`, `swarm`, `twin3d`, `weather`, `gis`, `atlas`
- **Healthcare Command Lead:** `network`, `missions`, `escalations`, `care-gaps`, `device-gaps`, `procurement`, `analytics`, `scenarios`, `whatif`, `compliance`, `workflows`, `audit`, `ask`, `swarm`, `twin3d`, `weather`, `gis`, `atlas`
- **Hospital Biomedical Engineer Manager:** `asset-health`, `missions`, `device-gaps`, `work-orders`, `procurement`, `tracker`, `forecast`, `scenarios`, `compliance`, `workflows`, `audit`, `ask`, `swarm`, `twin3d`, `weather`, `gis`, `atlas`
- **MedTech Vendor Service Manager:** `service`, `missions`, `device-gaps`, `work-orders`, `scenarios`, `workflows`, `audit`, `ask`, `swarm`, `twin3d`, `weather`, `gis`, `atlas`
- **Logistics & Supply Chain Manager:** `supply`, `shipments`, `missions`, `procurement`, `device-gaps`, `forecast`, `whatif`, `scenarios`, `workflows`, `audit`, `ask`, `swarm`, `twin3d`, `weather`, `gis`, `atlas`
- **Head Nurse:** `command-center`, `operations`, `missions`, `tracker`, `care-gaps`, `patients`, `workforce`, `care-plans`, `analytics`, `handover`, `whatif`, `forecast`, `ar`, `workflows`, `audit`, `ask`, `swarm`, `twin3d`, `weather`, `gis`, `atlas`
- **Administrator:** `admin`, `users`, `agent-runs`, `security`, `scenarios`, `compliance`, `workflows`, `audit`, `atlas`, `swarm`, `gis`, `weather`

## How it is enforced

1. A first gate refuses any `/api/` call without a session, except health, sign-in and device pages that carry their own signed token.
2. The route checks the signed session token, its expiry, revocation and whether the account is disabled.
3. The route checks the role against the policy file.
4. The query limits rows to the role’s hospital or patients. A record outside the scope answers 404 or 403.
5. Care evidence inside a shared workflow is removed for the vendor, logistics, network lead and administrator.

Hiding a menu item is never the only control. `tests/security/probe.py` and `test_restricted_apis_are_blocked` check the API directly.

## Change access

Edit `shared/access-policy.json`, run `npm test` and `npm run test:backend`, then restart. Do not add role checks only in the browser code.
