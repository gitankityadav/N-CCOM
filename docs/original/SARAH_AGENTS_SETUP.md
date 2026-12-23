# Sarah Agent Development Setup

## Protected baseline and development branch
- Protected working baseline: `feature/sarah-ai-assistant` (commit `b2aac1c`).
- New work: `feature/sarah-agents-development`.
- All changes in this branch are in the personal repository `gitankityadav/CCOM1`. Do not push to the company or legacy remotes.

## Get the development branch
From the CareCompass project root in PowerShell:

```powershell
git fetch ccom1
git checkout feature/sarah-agents-development
git pull ccom1 feature/sarah-agents-development
```

If the branch does not exist locally, use:
```powershell
git fetch ccom1
git switch --track -c feature/sarah-agents-development ccom1/feature/sarah-agents-development
```

## Start the application
Use the single root `.env` file for local values. If it does not exist, copy `.env.example` once and edit it; preserve any existing `.env`. Do not create backend- or server-specific env files.

Start the configured local services from the repository root:
```powershell
npm run local
```

For direct backend development, install `backend/requirements.txt` and run `backend/run.ps1`; it reads `BACKEND_HOST` and `BACKEND_PORT` from the root `.env`. The frontend uses the same file and follows those backend settings when `VITE_API_URL` is blank.

Frontend dependencies:
```powershell
npm install
```

If your backend dependencies are managed by a different existing lockfile or requirements file, follow that repository setup rather than creating a second environment.

## Agent IDs and scope
- H6 Nurse Assignment Agent: `H6_NURSE_ASSIGNMENT` — existing H6 workflow retained.
- Patient Care Agent: `PATIENT_CARE` — active patient records ordered by recorded acuity/risk fields.
- Clinical Alert Agent: `CLINICAL_ALERT` — unresolved risk-register entries and device alarms.
- Care Planning Agent: `CARE_PLANNING` — recorded non-completed therapy sessions.
- Handover Agent: `HANDOVER` — active patient census, pending therapy sessions and open device alarms for handover preparation.
- Operations Copilot: `OPERATIONS_COPILOT` — read-only counts from the existing operational tables.

The five new workspaces use the existing PostgreSQL tables. They are read-only decision-support views, not autonomous clinical AI, diagnoses, prescriptions, or write workflows. Clinical and operational actions must continue through existing authorised workflows and human approval.

## Access
The Sarah API endpoints require an authenticated Head Nurse session whose role is `Head Nurse` and employee ID is `NUR0001`. Existing H6 authorization and approval routes remain unchanged.

## Verification checklist
1. Sign in as Emily Carter / NUR0001.
2. Open Sarah; verify the robot is slightly larger and offset up/left from the bottom-right edge.
3. Open H6 and verify recommendations and approval/rejection still work as before.
4. Open each of the five new agents; verify the analysis progress state, calculated metrics, findings, priority colours, record evidence, refresh/recalculation, and source notice. Confirm the interface states the returned-record scope and does not present the rule-based checks as clinical decisions.
5. Sign in as a non-Head-Nurse account and verify Sarah/API access is denied.
6. Check backend `/api/health` and browser Network/Console for errors.

## Visual theme
- The app retains its light visual tone and existing page structure, with a pale blue gradient canvas, white surfaces, and restrained teal/blue/lavender/amber accents for a more colourful, responsive and professional hierarchy.
- Theme changes are CSS-only and do not change H6 scoring, approval, assignment, or audit behaviour.

## Rollback
To return to the protected H6/Sarah baseline, run from the project root:
```powershell
git fetch ccom1
git switch feature/sarah-ai-assistant
git pull ccom1 feature/sarah-ai-assistant
```
This switches your local working copy to the preserved baseline; it does not delete the development branch or its commits.


## Nursing Copilot and theme selector
- Nursing Copilot and Sarah use a shared right-edge alignment with a deliberate vertical gap; Copilot is above Sarah. The duplicate mascot in the Copilot chat header is removed.
- The Copilot mascot is `public/copilot-nurse.svg`.
- The palette control offers Sage Green, Ocean Blue, Lavender and Warm Neutral. The selected theme is stored in browser local storage.
- The Copilot API is `POST /api/sarah/copilot/chat`; it is restricted to authenticated Nurse and Head Nurse roles.
- Configure `OPENAI_API_KEY` in the backend environment. Optionally set `OPENAI_MODEL` (default `gpt-4.1-mini`). Never commit the key.
- Without the key, the endpoint returns clearly labelled offline nursing workflow guidance for common handover, escalation, care-plan, quality-indicator and workforce questions. This is a safe fallback, not a generative AI model. Configure the key for open-ended conversational AI.
- Current Copilot scope is nursing workflow and general nursing knowledge. It does not yet retrieve live patient records or approved policy documents. RAG, patient-context tools, conversation audit and approved workflow actions remain future work and require privacy/security review.

## Clinical classification and filters
See `CLINICAL_CLASSIFICATION_AND_COPILOT_PLAN.md` for verified available source fields, proposed six parent verticals, filter contract and clinical classification safeguards.
- Do not equate Critical acuity with ICU occupancy.
- Do not infer patient ICU location from encounter type.
- Do not add IC/Manager or seniority filters until authoritative HR fields are available.
- Do not alter acuity labels without clinical governance approval.

## Latest UI fixes
- Copilot launcher is positioned above Sarah with matching right alignment and non-overlapping spacing on desktop and mobile.
- The duplicate Copilot mascot in the chat header has been removed; the floating launcher remains.
- Copilot has a safe offline response mode when `OPENAI_API_KEY` is absent. Full open-ended AI answers still require a valid configured key.
- Dashboard styling now uses a brighter light palette, coloured KPI card accents and cleaner surface contrast without changing the existing page layout or Sarah/H6 workflow logic.
- Local browser verification is still required for responsive layout, Copilot responses, and H6 regression.
# Conversational Care Compass Copilot

The existing Copilot endpoint is `POST /api/sarah/copilot/chat` on the FastAPI
service (`BACKEND_PORT`); the Express API (`NODE_PORT`) forwards `/api/sarah/*` and
preserves the signed-in bearer token. Sarah's H6 and existing Sarah agent tools
are available only to Emily Carter's authenticated Head Nurse account. Other
roles receive only the read-only data tools allowed for their application role.

The Copilot is read-only. It can retrieve allowlisted PostgreSQL data and invoke
existing read-only Sarah/H6 recommendation functions. It has no write, approval,
assignment, or mutation tool. H6 recommendations still require the existing
Head Nurse approval workflow to change assignments.

To enable conversational model responses, set these values in the root `.env`
and restart FastAPI:

```dotenv
OPENAI_API_KEY=your-provider-key
OPENAI_MODEL=gpt-4.1-mini
```

The key remains backend-only. When a provider key is configured, the recent
conversation and records fetched by an authorized tool are sent to OpenAI to
compose the response. Do not enable this without the organization's approval
for that data sharing. Provider errors are returned as structured API errors;
the service does not fabricate a model response. Without a key, the API uses a
limited deterministic, read-only live-data mode and identifies that the model
is not configured. Free-form reasoning in that mode is intentionally limited.

Start FastAPI with `backend\\run.ps1` (PowerShell) and the frontend with
`npm run dev`. The optional Express service uses `NODE_HOST` and `NODE_PORT` from the same root `.env` via `npm run api:dev`.
