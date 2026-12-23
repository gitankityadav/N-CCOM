# API integration guide

## Sign in and start a workflow

```bash
TOKEN=$(curl -s http://127.0.0.1:8000/api/auth/login -H "Content-Type: application/json" \
  -d '{"login":"bio1001","password":"<from .local/auth/DEMO_PASSWORDS.md>"}' | python -c "import sys,json;print(json.load(sys.stdin)['access_token'])")

curl -s http://127.0.0.1:8000/api/command/workflows/DEVICE_FAILURE/start -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" -d '{"device_id":"DEV000946","failure_type":"Battery degradation","severity":"High"}'
```

The answer holds `run_id`. Read `GET /api/command/workflows/{run_id}` until `status` is `awaiting_approval`, `completed`, `failed` or `rejected`.

## Decide

`approvals[]` in that answer holds the pending decision with `fields`, `checklist` and `can_decide`.

```json
POST /api/command/approvals/{approval_id}/decide
{"approve": true, "choice": {"technician_id": "TEC024", "replacement_id": "DEV001733"}, "checklist_confirmed": true, "note": ""}
```

A second decision answers 409. Rejecting needs a note.

## Connect a real system

| System | Where to connect | Still needed |
|---|---|---|
| EHR (FHIR) | A job that fills `patients`, `therapy_sessions` and `risk_register` | Contract, consent, identity matching |
| Device telemetry | Update `medical_devices` readings and insert `device_alarms` | Device gateway |
| Indoor location | Write `cc_device_placement` | Location vendor |
| Ticketing or ERP | Read `service_tickets` and `cc_requisitions`; purchase numbers here are simulated | Vendor API |
| Email or SMS | Send from `cc_notifications` | Provider and consent |
| Single sign-on | Replace `authenticate` in `app/auth.py`; keep the role names | Identity provider |

None of these is connected today.

## Express gateway

`server/` forwards `/api` to FastAPI and has no database access. It is optional and is not started by `npm run local`.
