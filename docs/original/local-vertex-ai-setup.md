# Vertex AI provider setup

Care Compass uses one provider implementation and the existing settings in the
repository-root `.env`. The Google GenAI SDK uses Application Default
Credentials (ADC): local credentials during development and the Cloud Run
runtime service identity in production. Application code does not load a
service-account key or require a JSON key file.

## Local development

Local setup is optional. Gemini remains disabled unless both existing flags are
enabled. Use an approved developer identity and local ADC; do not use Reshma's
production service-account credentials. If ADC is already provisioned, the
application uses it without any additional credential configuration. This
project does not install `gcloud`, initiate login, or make a Vertex request as
part of readiness checks.

When an authorized developer has Google Cloud CLI already installed, the
interactive ADC command is `gcloud auth application-default login`. Run it
yourself only after the project owner approves the development project. The
application never prints or stores the resulting credential contents.

Configure only the existing variables in root `.env` after the project owner
approves the development project, Vertex inference location, and model:

- `GOOGLE_GENAI_USE_VERTEXAI=true`
- `GOOGLE_CLOUD_PROJECT=<approved development project ID>`
- `GOOGLE_CLOUD_LOCATION=<approved inference location>`
- `GEMINI_MODEL=<approved model name>`
- `CARECOMPASS_ENABLE_GEMINI=true` only after local credentials are ready

Do not duplicate these variables in frontend/Vite configuration. Do not put
credentials in `.env.example`, source files, or browser environment variables.

Run the network-free readiness diagnostic from the repository root:

```powershell
.\backend\.venv\Scripts\python.exe .\scripts\check_vertex_readiness.py
```

It reports configuration presence, whether a local ADC credential file can be
parsed without refreshing it, and (when local prerequisites exist) whether the
SDK client can be constructed. Client construction is not an inference test.
The diagnostic does not check Vertex API enablement, billing, IAM, or model
availability because it makes no network request.

## Production responsibilities

Reshma owns the production project, inference location, model approval, Vertex
API/billing/IAM readiness, and Cloud Run configuration. Configure the same
existing variables through the approved Cloud Run environment mechanism, with
Gemini enabled only after validation. Cloud Run should use its existing runtime
service identity and ADC discovery; do not configure a service-account JSON
file or copy local developer credentials into the service.

Apply the Sarah conversation table migration through the approved production
schema migration process before deploying this backend version. Runtime access
needs the table's ordinary read/write privileges. No production project ID,
region, credentials, or deployment settings are specified by this repository.

## Failure categories

- **Configuration missing/rejected:** verify the approved project, inference
  location, and model values.
- **Local credentials unavailable:** provision approved local ADC; no
  production key is required.
- **Authentication/permission denied:** have the environment owner verify the
  local identity or Cloud Run service identity permissions.
- **Rate limited / timed out / provider unavailable:** retry only after the
  corresponding service issue clears. Deterministic H6 remains available.
- **API, billing, or model access unverified:** ask the project owner; the
  network-free diagnostic does not claim these are ready.
