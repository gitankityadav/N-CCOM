# AI provider configuration

NCCOM works without any AI key. Every agent first computes a deterministic, rule-based result from the database (eligibility, safety checks, ranking candidates). Where an agent is configured for it, Gemini then reasons over that evidence: it orders the options the rules allowed and explains them. Gemini never adds an option the rules rejected, never changes a record, and every change still needs a person's approval.

## Which agents use Gemini

24 agents are registered. **17** use rules + Gemini (C1, H1, H2, H3, H5, H6, M2, M3, M4, M5, M6, S1, S2, S3, S4, S5, S6). **7** are rules only by design (C2, C3, C4, C5, C6, H4, M1). The Agent atlas screen shows this per agent, and every result says whether Gemini answered, came from the cache, or fell back to rules ("Rules only"). A rule-based result is never labelled as Gemini.

In the nurse-matching workflow (missed therapy), H6 ranks the eligible nurses with Gemini and H5 prepares the recovery plan with Gemini; the Head Nurse approves any change of nurse. Copilot (formerly Ask Care Compass) answers with Gemini using read-only agent tools when Gemini is available, otherwise with rules, and labels which. Sarah coordinates the care agents H1 to H6: rules decide which agents a request needs (Gemini only when no rule matches), and each agent then gives its own Gemini reasoning, labelled with its real status.

## Choose one provider

There is **no silent fallback between providers**. The app uses exactly the provider selected by `GOOGLE_GENAI_USE_VERTEXAI`; if that provider fails, the agent falls back to its rules and says so.

### Option 1: Gemini Developer API (Google AI Studio key)

```dotenv
CARECOMPASS_ENABLE_GEMINI=true
GOOGLE_GENAI_USE_VERTEXAI=false
GEMINI_API_KEY=<key from https://aistudio.google.com/apikey>
GEMINI_MODEL=gemini-3.5-flash-lite
```

### Option 2: Vertex AI, express mode (API key)

1. In the Google Cloud project that will be billed, enable the **Vertex AI / Agent Platform API** (`aiplatform.googleapis.com`) and make sure billing is enabled.
2. With that project selected, create a key on the studio **API Keys** page: https://console.cloud.google.com/agent-platform/studio/settings/api-keys (Google's guide: https://docs.cloud.google.com/gemini/platform/models/start/api-keys). A key created under APIs & Services → Credentials must be bound to a service account and allowed to call `aiplatform.googleapis.com`.
3. In `.env`:

```dotenv
CARECOMPASS_ENABLE_GEMINI=true
GOOGLE_GENAI_USE_VERTEXAI=true
VERTEX_API_KEY=<the new key>
GOOGLE_CLOUD_PROJECT=
GOOGLE_CLOUD_LOCATION=
```

Leave `GOOGLE_CLOUD_PROJECT` and `GOOGLE_CLOUD_LOCATION` blank: the key selects the project. `GEMINI_API_KEY` can stay, so you can switch back by setting `GOOGLE_GENAI_USE_VERTEXAI=false`. A key only works for the project it was created in; a 403 "API has not been used in project N" names the key's project.

### Option 3: Vertex AI with Application Default Credentials (production)

For Cloud Run, use the service's identity instead of a key:

```dotenv
CARECOMPASS_ENABLE_GEMINI=true
GOOGLE_GENAI_USE_VERTEXAI=true
GOOGLE_CLOUD_PROJECT=<project id>
GOOGLE_CLOUD_LOCATION=global
VERTEX_API_KEY=
```

Give the Cloud Run service account the **Vertex AI User** role (`roles/aiplatform.user`). Locally, `gcloud auth application-default login` provides the credentials. When project and location are set, they take precedence over any key.

## Check which provider is really used

After changing `.env`, restart (`npm run local:stop`, then `npm run local`), then:

```powershell
npm run local:check -- --gemini
```

This sends one small real request and prints, for example, `OK  Gemini: answered in 2700 ms (Vertex AI (express mode), gemini-3.5-flash-lite)`. The administrator's **System health** screen shows the same provider, model, last success and last error, and **Agent executions** shows per run whether Gemini was used. Keys are never shown.

## Cost and limits

- `CARECOMPASS_AI_MAX_CALLS_PER_MINUTE` (default 20) caps calls for the whole API; above it, agents use rules and say so.
- Identical requests are answered from a short cache (`cache_hit` in the records).
- Set `GEMINI_PRICE_INPUT_PER_MTOK` and `GEMINI_PRICE_OUTPUT_PER_MTOK` to see a cost estimate on System health.

## Data sent to Google

Agent evidence (synthetic records within the user's scope, with identifiers) and typed questions. Use synthetic data, or get approval for the data and the provider first.
