# Care Compass Gemini and Sarah Copilot

## Current design

Gemini is an optional reasoning provider for the existing `/api/sarah/copilot/chat` endpoint. It does not replace Care Compass data tools or agent business logic.

- The Head Nurse Copilot can call the existing read-only Sarah workspaces and H6 recommendation function.
- Role-scoped dataset search remains limited by `ROLE_DATASETS` and the authenticated user's role.
- H6's recorded specialty, active status, hospital, capacity and ranking checks stay in `backend/app/routes/h6_agent.py`. Copilot tools cannot approve, reject, assign, or update records.
- Existing Sarah workspace API codes are `PATIENT_CARE`, `CLINICAL_ALERT`, `CARE_PLANNING`, `HANDOVER`, and `OPERATIONS_COPILOT`. The codebase does not currently define H1/H2/H3/S3 agent IDs.
- Gemini function calls are manually handled by the backend. Automatic SDK function execution is disabled. The backend validates and runs only existing declared tools, with a maximum of four model rounds and eight tool calls per message.
- Provider context is bounded and selected unnecessary identifiers/free text are removed before tool results are sent to Gemini. Recent user/assistant conversation text is sent when Gemini is enabled so follow-up questions can be resolved.

Gemini is disabled by default and can only be used in non-production with the configured isolated loopback database. The React/Vite frontend never exposes the Gemini key.

## Configuration

Set these variables in the ignored root `.env` file:

```dotenv
CARECOMPASS_ENABLE_GEMINI=false
GEMINI_API_KEY=
GEMINI_MODEL=gemini-3.8-flash
```

The default remains disabled. To test, obtain a key through the organization-approved Google process, place it in `GEMINI_API_KEY`, and set `CARECOMPASS_ENABLE_GEMINI=true`. Keep the key backend-only; never put it in a `VITE_*` variable or commit it. Do not paste it into terminals, issue reports, logs, or this document.

The configured default model is `gemini-3.8-flash`. The model ID is configurable via `GEMINI_MODEL`. Verify model availability and organization policy before enabling it.

### Privacy and data handling

When enabled, the user's recent conversation and only the results needed by invoked tools are sent from the backend to Google's Gemini Developer API. Use synthetic/local test records until the organization has approved the provider, account, data-processing terms, and any use of clinical or identifying information. The integration does not send a database connection string, session secret, or API key as prompt content.

## Install and run

From the project root, install the backend requirements into the existing local virtual environment:

```powershell
.\backend\.venv\Scripts\python.exe -m pip install -r .\backend\requirements.txt
```

Then restart the local services so the backend receives the configuration:

```powershell
npm run local:stop
npm run local
```

Check the baseline with `npm run local:check`. Starting Gemini does not require a database migration or schema change.

## Copilot and agent checks

Sign in as an authorized account and ask the Copilot a natural-language question. For current operational facts, use questions that identify the relevant patient, time range, or operational topic. Follow-ups can refer to results already in the conversation.

For Sarah workspaces, ask for an active-patient overview, open alerts, pending therapy sessions, a handover summary, or an operations snapshot. These call existing read-only tools. They remain restricted to the Head Nurse account.

For H6, explicitly name a patient ID and a nurse specialty recorded in the database. H6 returns ranked eligible candidates only. A model explanation is not approval; existing explicit Head Nurse approval and audit workflow remains required for assignment changes.

Check the Copilot status label:

- `Gemini · role-scoped live tools`: Gemini answered; the backend reports any tools invoked.
- `Gemini unavailable · live-data fallback`: Gemini was unavailable and the existing offline path handled the request where supported.
- `Live data · model not configured`: Gemini is disabled or unavailable to the current local environment; offline capabilities remain in use.

## Disable and troubleshoot

Set `CARECOMPASS_ENABLE_GEMINI=false` in the root `.env`, then restart with `npm run local:stop` and `npm run local`. When disabled, existing offline Copilot behavior and all direct agent/workflow endpoints continue to work.

- Gemini mode does not appear: verify the feature flag, key presence, exact local DB target, non-production mode, and restart the backend.
- SDK import error: install `backend/requirements.txt` using the project's backend virtual environment.
- Rate limit, API error, or timeout: the backend logs only the failure category; no key or prompt is logged. Offline behavior is used where it can answer without making unsupported claims.
- Model not found or unavailable: verify `GEMINI_MODEL` against the current Google AI for Developers model list and the approved project’s access.
- For anything not supported by the deterministic fallback, the Copilot says conversational reasoning is unavailable rather than inventing an answer.

## Rollback

The pre-change snapshot is in the ignored local folder `.local/checkpoints/gemini-integration-before/`. It records branch `feature/sarah-agents-development` and the pre-change HEAD. To roll back only this integration:

1. Stop frontend and backend with `npm run local:stop`; PostgreSQL remains running.
2. Copy the checkpointed versions of `backend/app/config.py`, `backend/app/routes/sarah_copilot.py`, `scripts/local.ps1`, `backend/run-local.ps1`, `backend/requirements.txt`, `src/App.jsx`, `src/styles/app.css`, and `GEMINI_SETUP.md` back to their matching project paths.
3. Remove only the new files `backend/app/gemini_provider.py` and `backend/tests/test_gemini_provider.py`. `GEMINI_SETUP.md` is an existing tracked document; restore its checkpointed version instead of deleting it.
4. Run `npm run local` and `npm run local:check`.

Do not reset the branch or restore any other worktree files. This integration does not change the database schema or operational records.

## Official Gemini references

- [Google Gen AI Python SDK](https://googleapis.github.io/python-genai/)
- [Gemini API function calling](https://ai.google.dev/gemini-api/docs/function-calling)
- [Gemini API models](https://ai.google.dev/gemini-api/docs/models)
