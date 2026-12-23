# Gemini and Vertex AI setup

The application runs without this. **I had no Google credentials, so no call to the real Gemini service has been made from this build.** The full request path was tested with Google’s SDK against a local stand-in server; see TESTING_AND_VALIDATION.md.

Turning Gemini on sends agent evidence and typed questions to Google. Use synthetic data, or get approval for the data first. Google may charge for calls.

## Option A: Vertex AI

1. In a Google Cloud project you are allowed to use, have its owner enable the Vertex AI API and give your account the **Vertex AI User** role.
2. Install the Google Cloud CLI and sign in on this computer:

   ```powershell
   gcloud auth application-default login
   ```

3. Edit `.env`:

   ```dotenv
   CARECOMPASS_ENABLE_GEMINI=true
   GOOGLE_GENAI_USE_VERTEXAI=true
   GOOGLE_CLOUD_PROJECT=your-project-id
   GOOGLE_CLOUD_LOCATION=global
   GEMINI_MODEL=gemini-3.8-flash
   ```

4. Check the settings without contacting Google:

   ```powershell
   backend\.venv\Scripts\python.exe scripts\check_vertex_readiness.py
   ```

No key file is needed. Do not download a service-account key.

## Option B: Gemini Developer API key

For quick tests with synthetic data only.

```dotenv
CARECOMPASS_ENABLE_GEMINI=true
GOOGLE_GENAI_USE_VERTEXAI=false
GEMINI_API_KEY=your-key
GEMINI_MODEL=gemini-3.8-flash
```

## Confirm it works

1. Run `npm run local:stop`, then `npm run local`.
2. Run `npm run local:check -- --gemini`. This sends one small request and reports whether Gemini answered.
   Without `--gemini`, the check reports only whether Gemini is configured.
3. Or sign in as the administrator and choose **Test the connection** in System health.
4. As Biomedical, open **Agent atlas**, run **M5** for a device, and look for “Gemini reasoning”. It shows Gemini's
   priority among the eligible replacements and technicians, the model, and the tokens used.

## Model tiers and cost

Nine agents have simple reasoning tasks and run on the **light** tier; the other eight use the **standard** tier.
`docs/AI_AGENT_INVENTORY.md` lists the tier of each agent.

```dotenv
GEMINI_MODEL=gemini-3.8-flash        # standard tier
GEMINI_MODEL_LIGHT=                  # optional cheaper model for the light tier; blank uses GEMINI_MODEL
GEMINI_PRICE_INPUT_PER_MTOK=0        # optional USD per million input tokens, for cost estimates only
GEMINI_PRICE_OUTPUT_PER_MTOK=0       # optional USD per million output tokens (thinking tokens count as output)
```

Take prices from Google's current price list for your model and region. The application never guesses a price:
with 0 it shows "Prices not set". **System health → Gemini usage and cost** shows tokens (input, output and
thinking), cache-hit rate, how often agents fell back to rules, and the estimated cost per agent.

## Error codes

| Code | Usual cause |
|---|---|
| `authentication_failed` | Sign-in expired, role missing or API not enabled |
| `configuration_rejected` | Wrong project, location or model name |
| `rate_limited` | Quota reached |
| `timeout` | No answer within `CARECOMPASS_AI_TIMEOUT_SECONDS` |
| `invalid_response` | The answer failed validation and was refused: wrong schema, an evidence ref or option that was not supplied, a claim that an action was done, or dosing advice |
| `local_rate_limit` | `CARECOMPASS_AI_MAX_CALLS_PER_MINUTE` was reached; recorded as skipped |
| `circuit_open` | Calls are paused for 60 seconds after three failures |

## Limits you can set

`CARECOMPASS_AI_MAX_CALLS_PER_MINUTE` and `CARECOMPASS_AI_TIMEOUT_SECONDS` in `.env`. Set a budget alert in Google Cloud as well.

Never put a key in a `VITE_` variable. The build refuses names that look like secrets.
