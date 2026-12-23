# Demonstration sign-in details

These accounts exist only for local demonstrations. They hold no real person’s data. The database and `.local/auth/demo-accounts.json` store Argon2id hashes, not these passwords.

**Passwords are not in this repository.** The first `npm run local` gives every account a new random password and writes them to `.local/auth/DEMO_PASSWORDS.md` on your computer only (git-ignored). `python backend/scripts/provision_accounts.py --rotate` replaces them.

| Persona | User name | Email | System role |
|---|---|---|---|
| Patient Care Coordinator | `pcc1001` | `maya.patel@carecompass.demo` | | Patient Care Coordinator |
| Clinical Care Nurse | `nur00380` | `jamie.rodriguez@carecompass.demo` | | Nurse |
| Healthcare Command Lead | `lead1001` | `rohan.menon@carecompass.demo` | | Healthcare Command Lead |
| Hospital Biomedical Engineer Manager | `bio1001` | `kavya.rao@carecompass.demo` | | Biomedical Engineer Manager |
| MedTech Vendor Service Manager | `ven1001` | `daniel.brooks@carecompass.demo` | | Vendor Service Manager |
| Logistics & Supply Chain Manager | `log1001` | `neha.kapoor@carecompass.demo` | | Logistics Manager |
| Administrator | `adm1001` | `admin@carecompass.demo` | | Administrator |
| Head Nurse (from the original application) | `0001` | `emily.carter@carecompass.demo` | | Head Nurse |

Sign in with either the user name or the email address. There is one sign-in page, and the dashboard for the role opens by itself.

## What each account can do

### Patient Care Coordinator

- **Name:** Maya Patel
- **Home dashboard:** `coordination`
- **Records:** Records for Boston Community Hospital (HOSP0034)
- **Can start:** Weather disruption, Missed therapy, Equipment request
- **Can approve:** coordinator visits, coordinator therapy
- **Other permissions:** gap policy, visit update, care plan update
- **Agents:** H1, H2, H3, H4, H5, H6, C1, C4, S1, S4, S6, C5, S3, S5
- **Try this:** Open Coordination desk. Under “Needs you now”, choose Recover on a missed session, then approve the plan.

### Clinical Care Nurse

- **Name:** Jamie Rodriguez
- **Home dashboard:** `my-shift`
- **Records:** Only patients assigned to nurse NUR00380
- **Can start:** Device failure, Equipment request
- **Can approve:** nurse bedside
- **Other permissions:** visit update, handover write
- **Agents:** H1, H2, H3, H4, H5, C4, S6, C5, S3, S5
- **Try this:** Open My shift. Report a device failure, or confirm a replacement under Task flow after Biomedical approves it.

### Healthcare Command Lead

- **Name:** Rohan Menon
- **Home dashboard:** `network`
- **Records:** Operational records for all hospitals, without patient names
- **Can start:** Weather disruption
- **Can approve:** requisition order
- **Other permissions:** gap policy, risk accept
- **Agents:** C1, C2, C3, C6, S1, S2, S4, S6, M3, M6, C5, S3, S5
- **Try this:** Open Network command. Start “Respond to weather” with a demo preset, then follow it under Escalations & risks.

### Hospital Biomedical Engineer Manager

- **Name:** Dr. Kavya Rao
- **Home dashboard:** `asset-health`
- **Records:** Records for Boston Community Hospital (HOSP0034)
- **Can start:** Device failure, Device recall
- **Can approve:** biomed device plan, biomed recall plan, equipment allocation, requisition need
- **Other permissions:** work order schedule, work order progress, work order verify, work order create, gap policy, requisition scan, preposition
- **Agents:** M1, M2, M3, M4, M5, M6, S1, S6, C1, C4, C5, S3, S5
- **Try this:** Open Asset health. Report a device failure, then approve the plan under Task flow. Accept and close jobs in Work orders.

### MedTech Vendor Service Manager

- **Name:** Daniel Brooks
- **Home dashboard:** `service`
- **Records:** Operational records for all hospitals, without patient names
- **Can start:** Device recall
- **Can approve:** nothing
- **Other permissions:** work order schedule, work order progress
- **Agents:** M1, M3, M5, M6, S1, S6, C4, C5, S3, S5
- **Try this:** Open Service & lifecycle. Respond to a recall. In Work orders, schedule a technician and record the four evidence items.

### Logistics & Supply Chain Manager

- **Name:** Neha Kapoor
- **Home dashboard:** `supply`
- **Records:** Operational records for all hospitals, without patient names
- **Can start:** Weather disruption
- **Can approve:** logistics reroute, requisition need, requisition order
- **Other permissions:** requisition scan, requisition receive, shipment update, preposition
- **Agents:** S1, S2, S4, S6, C1, C4, C5, S3, S5
- **Try this:** Open Supply & stock. Respond to weather and approve the shipment plan. In Procurement, choose Check stock.

### Administrator

- **Name:** Alex Morgan
- **Home dashboard:** `admin`
- **Records:** Operational records for all hospitals, without patient names
- **Can start:** no workflow
- **Can approve:** nothing
- **Other permissions:** read only
- **Agents:** C2, C3, C6, S1, C5, S3, S5
- **Try this:** Open System health. Test the Gemini connection. In Users & roles, reset a password or disable an account.

### Head Nurse (from the original application)

- **Name:** Emily Carter
- **Home dashboard:** `command-center`
- **Records:** Records for Boston Community Hospital (HOSP0034)
- **Can start:** Device failure, Missed therapy, Equipment request
- **Can approve:** nurse bedside, head nurse assignment, equipment allocation
- **Other permissions:** gap policy, visit update, handover write, care plan update
- **Agents:** C1, C2, C4, H1, H2, H3, H4, H5, H6, S4, S6, M2, C5, S3, S5
- **Try this:** Open Command centre. Approve a nurse change or an equipment request. “Classic view” in the account menu opens the original screens.

## Rotate the passwords

From the project folder, after the first `npm run local`:

```powershell
backend\.venv\Scripts\python.exe backend\scripts\provision_accounts.py --rotate
```

The command stores only hashes and writes the new passwords once to `.local/auth/NEW_PASSWORDS.txt`. Save them, then delete that file. Restart the application afterwards. The administrator can also reset one account in **Users & roles**. After a rotation, the table above is out of date.

## Safeguards

- Five failed attempts for one account, or 30 from one address, pause sign-in for five minutes.
- Sessions last eight hours. Signing out revokes the session.
- Disabling an account stops its current sessions.
- When `NODE_ENV=production`, demonstration accounts are refused.
