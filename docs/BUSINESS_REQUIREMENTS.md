# Business requirements

Taken from your master prompt, the handover’s user stories and the simulation.

| ID | Requirement | Where it is met |
|---|---|---|
| BR1 | One application, one sign-in page, no CARE/DEVICE switch | `src/main.jsx`, `src/command/SignIn.jsx` |
| BR2 | The role opens its own dashboard, menu, records and agents | `shared/access-policy.json`, `/api/command/me`, `/home` |
| BR3 | Six personas and an administrator with different work | PERSONA_AND_RBAC_GUIDE.md |
| BR4 | A device problem is handled from report to verified repair without leaving a patient without a device | Device failure and Device recall workflows |
| BR5 | Weather effects on deliveries and home visits are handled by the people who own them | Weather disruption workflow |
| BR6 | A missed session leads to a recovery plan | Missed therapy workflow |
| BR7 | A nurse can ask for equipment and confirm it at the bedside | Equipment request workflow |
| BR8 | A person approves every change to a patient’s device, nurse or visit | Approval gates |
| BR9 | Every action has a named actor and time | `audit_log`, Audit trail |
| BR10 | Agents use Gemini through one configurable provider and stay honest without it | `app/command/ai.py` |
| BR11 | Existing data, API, business rules and scenarios keep working | Original routes and tests kept |
| BR12 | Stock is reordered with two approvals | Procurement |
| BR13 | Runs on one Windows computer without cloud services | `scripts/local.mjs` |

## Safety rules

- A device is not offered when it is recalled, in use, overdue for maintenance, in service, not operational, below health score 60 or below 20% battery.
- A recalled device can move only to quarantine. Closing its work order does not release it.
- When a replacement is planned, the patient stays linked to the old device until a nurse confirms the new one at the bedside.
- A work order closes only with four evidence items, and the vendor cannot close it.
- Orders above $25,000 need the Healthcare Command Lead.

## Assumptions to confirm with your leads

The numbers above, the weather limits, failure-risk weights, demand rates and patient-priority order are **demonstration values**. Clinical, biomedical and safety leads must set the real ones.
