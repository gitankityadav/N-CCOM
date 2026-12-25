# Deployment handover: Google Cloud (Cloud Run, Cloud SQL, Vertex AI)

For the engineer deploying NCCOM in the TCS Google Cloud environment. Nothing in this repository deploys by itself, and nothing has been deployed to TCS resources.

> **Tested status.** The application, its database setup and Vertex AI client code are tested locally. The container files in `deploy/` were written for this handover but **have not been built or run** (Docker was not available on the development machine). Build and smoke-test them in a TCS sandbox project first.

Keep TCS production credentials completely separate from any personal development keys: new project, new service accounts, new secrets. Never copy a developer's `.env`.

## Architecture

```
Browser ──https──> Cloud Run "nccom-web"  (nginx: React build + forwards /api)
                         │  /api/*
                         ▼
                   Cloud Run "nccom-api"  (FastAPI, 1 instance, CPU always allocated)
                     ├─ sidecar: Cloud SQL Auth Proxy on 127.0.0.1:5432 ──> Cloud SQL for PostgreSQL 16+
                     ├─ Vertex AI (Gemini) via the service account (ADC)
                     ├─ Open-Meteo (weather), OSRM (routing)
                     └─ Secret Manager: DB_PASSWORD, CARECOMPASS_SESSION_SECRET
```

The browser only ever talks to `nccom-web`; it forwards `/api` to `nccom-api` exactly as the local website does, so no API URL is built into the website and no CORS setting is needed.

## Two deployment modes. Choose consciously

| | A. Demonstration (synthetic data) | B. Production (real users) |
|---|---|---|
| Sign-in | Demo accounts (hashed file from Secret Manager) | Single sign-on. **Not implemented yet: needs development work** |
| `NODE_ENV` | `development` | `production` (demo accounts refused) |
| Data | Synthetic workbook | Real data only after clinical, privacy and security approval |
| Works without code changes | Yes | No |

Everything below describes mode A, plus what to change for B.

## 1. Project and APIs

```bash
gcloud config set project <TCS_PROJECT_ID>
gcloud services enable run.googleapis.com sqladmin.googleapis.com secretmanager.googleapis.com \
  artifactregistry.googleapis.com cloudbuild.googleapis.com aiplatform.googleapis.com
gcloud artifacts repositories create nccom --repository-format=docker --location=<REGION>
```

## 2. Service accounts and permissions

| Account | Roles |
|---|---|
| `nccom-api@<PROJECT>.iam.gserviceaccount.com` | `roles/cloudsql.client`, `roles/aiplatform.user`, `roles/secretmanager.secretAccessor` (on the NCCOM secrets only), `roles/logging.logWriter` |
| `nccom-web@<PROJECT>.iam.gserviceaccount.com` | `roles/logging.logWriter` |
| Deployer (a person or CI) | `roles/run.admin`, `roles/iam.serviceAccountUser` on the two accounts, `roles/artifactregistry.writer`, `roles/cloudbuild.builds.editor` |

Vertex AI uses the API service account (Application Default Credentials). **No API key is needed or wanted in production.**

## 3. Database (Cloud SQL for PostgreSQL 16 or newer)

```bash
gcloud sql instances create nccom-db --database-version=POSTGRES_16 --region=<REGION> --tier=db-custom-1-3840 \
  --storage-auto-increase --backup-start-time=02:00
gcloud sql databases create care_compass --instance=nccom-db
gcloud sql users create care_compass_app --instance=nccom-db --password=<generated>
```

Load the schema and data **once**, from an administrator workstation that has this repository, Node.js, Python and the [Cloud SQL Auth Proxy](https://cloud.google.com/sql/docs/postgres/sql-proxy):

```powershell
cloud-sql-proxy <PROJECT>:<REGION>:nccom-db --port 5433        # leave running in its own terminal
$env:DB_HOST="127.0.0.1"; $env:DB_PORT="5433"; $env:DB_NAME="care_compass"; $env:DB_USER="care_compass_app"
$env:DB_PASSWORD="<generated>"; $env:PGSSLMODE="disable"; $env:DATABASE_URL=""; $env:CARECOMPASS_LOCAL_DATABASE_ONLY="true"
$env:PGPASSWORD=$env:DB_PASSWORD
psql -h 127.0.0.1 -p 5433 -U care_compass_app -d care_compass -v ON_ERROR_STOP=1 -f server/sql/001_care_compass_schema.sql
npm --prefix server install; npm --prefix server run db:import          # synthetic dataset, mode A only
psql -h 127.0.0.1 -p 5433 -U care_compass_app -d care_compass -v ON_ERROR_STOP=1 -f server/sql/003_normalize_icu_capacity.sql
backend\.venv\Scripts\python.exe backend\scripts\migrate.py              # applies backend/migrations, safe to repeat
```

(PGSSLMODE=disable is correct here because the proxy encrypts the connection itself.) Run `migrate.py` the same way before deploying any version that adds a migration.

## 4. Secrets (Secret Manager)

```bash
printf '%s' '<generated db password>'      | gcloud secrets create nccom-db-password --data-file=-
openssl rand -hex 32 | tr -d '\n'          | gcloud secrets create nccom-session-secret --data-file=-
```

Mode A demo accounts: on the administrator workstation run `backend\.venv\Scripts\python.exe backend\scripts\provision_accounts.py` against a local copy, then store the hashed file `.local/auth/demo-accounts.json` as secret `nccom-demo-accounts` and hand the plain passwords (`.local/auth/DEMO_PASSWORDS.md`) to the demo users through a secure channel. The mounted secret is read-only, so password resets and account disabling in the Users screen will not persist across restarts; rotate by updating the secret.

## 5. Build the images

```bash
gcloud builds submit --config deploy/cloudbuild.yaml --substitutions=_REGION=<REGION>,_REPO=nccom,_TAG=<git-sha>
```

## 6. Deploy the API

The API keeps workflow runs, the Gemini call budget and sign-in throttling in its own process, and runs workflows in background threads. Therefore: **exactly one instance** and **CPU always allocated**.

Create `api-service.yaml` (multi-container service with the Cloud SQL Auth Proxy as a sidecar, so the database is on `127.0.0.1` for the API):

```yaml
apiVersion: serving.knative.dev/v1
kind: Service
metadata:
  name: nccom-api
  annotations: { run.googleapis.com/ingress: all }
spec:
  template:
    metadata:
      annotations:
        autoscaling.knative.dev/minScale: "1"
        autoscaling.knative.dev/maxScale: "1"
        run.googleapis.com/cpu-throttling: "false"
        run.googleapis.com/container-dependencies: '{"api":["cloudsql"]}'
    spec:
      serviceAccountName: nccom-api@<PROJECT>.iam.gserviceaccount.com
      containers:
        - name: api
          image: <REGION>-docker.pkg.dev/<PROJECT>/nccom/nccom-api:<git-sha>
          ports: [{ containerPort: 8080 }]
          env:
            - { name: NODE_ENV, value: development }        # mode A. Mode B: production
            - { name: DB_HOST, value: 127.0.0.1 }
            - { name: DB_PORT, value: "5432" }
            - { name: DB_NAME, value: care_compass }
            - { name: DB_USER, value: care_compass_app }
            - { name: PGSSLMODE, value: disable }           # the proxy encrypts to Cloud SQL
            - { name: CARECOMPASS_LOCAL_DATABASE_ONLY, value: "true" }
            - { name: BACKEND_HOST, value: 0.0.0.0 }
            - { name: BACKEND_PORT, value: "8080" }
            - { name: FRONTEND_HOST, value: 0.0.0.0 }
            - { name: FRONTEND_PORT, value: "8080" }
            - { name: CARECOMPASS_DEMO_ACCOUNTS_FILE, value: /secrets/accounts/demo-accounts.json }   # mode A only
            - { name: CARECOMPASS_ENABLE_PATIENT_SIMULATOR, value: "false" }
            - { name: CARECOMPASS_ENABLE_GEMINI, value: "true" }
            - { name: GOOGLE_GENAI_USE_VERTEXAI, value: "true" }
            - { name: GOOGLE_CLOUD_PROJECT, value: <PROJECT> }
            - { name: GOOGLE_CLOUD_LOCATION, value: global }
            - { name: GEMINI_MODEL, value: gemini-3.8-flash }
            - { name: CARECOMPASS_WEATHER_PROVIDER, value: open-meteo }
            - { name: CARECOMPASS_ROUTING_PROVIDER, value: osrm }
            - { name: CARECOMPASS_OSRM_URL, value: <your OSRM server, not the public demo> }
            - name: DB_PASSWORD
              valueFrom: { secretKeyRef: { name: nccom-db-password, key: latest } }
            - name: CARECOMPASS_SESSION_SECRET
              valueFrom: { secretKeyRef: { name: nccom-session-secret, key: latest } }
          volumeMounts: [{ name: accounts, mountPath: /secrets/accounts }]
          startupProbe: { httpGet: { path: /api/health }, periodSeconds: 5, failureThreshold: 24 }
          livenessProbe: { httpGet: { path: /api/health }, periodSeconds: 30 }
          resources: { limits: { cpu: "1", memory: 1Gi } }
        - name: cloudsql
          image: gcr.io/cloud-sql-connectors/cloud-sql-proxy:2
          args: ["--port=5432", "--health-check", "--http-address=0.0.0.0", "<PROJECT>:<REGION>:nccom-db"]
          startupProbe: { httpGet: { path: /startup, port: 9090 }, periodSeconds: 2, failureThreshold: 30 }
          resources: { limits: { cpu: "0.5", memory: 256Mi } }
      volumes:
        - name: accounts
          secret: { secretName: nccom-demo-accounts, items: [{ key: latest, path: demo-accounts.json }] }
```

```bash
gcloud run services replace api-service.yaml --region=<REGION>
```

Shared settings such as `shared/access-policy.json` are inside the image. Migrations are **not** run at startup; run them as in step 3.

## 7. Deploy the website

```bash
gcloud run deploy nccom-web --region=<REGION> \
  --image=<REGION>-docker.pkg.dev/<PROJECT>/nccom/nccom-web:<git-sha> \
  --service-account=nccom-web@<PROJECT>.iam.gserviceaccount.com \
  --set-env-vars=API_ORIGIN=https://<nccom-api URL without trailing slash> \
  --allow-unauthenticated --port=8080
```

The website's health check is `/healthz`. It sends the same Content-Security-Policy and security headers as the local site.

## 8. Check

1. `https://<nccom-web URL>/` shows the sign-in page; sign in as the administrator.
2. **System health** shows database connected, `Vertex AI` as Gemini provider, weather and routing reachable.
3. Run one agent from **Agent atlas** and one workflow from **Task flow**; **Agent executions** shows "Available" in the Gemini column for that run.

## 9. Monitoring and logging

- Both services log to stdout; Cloud Logging collects it. The API never logs keys or patient details beyond identifiers.
- Alert on: Cloud Run 5xx rate, API restarts, Cloud SQL CPU/storage/connections, and Vertex AI errors (`reasoning unavailable` warnings in the API log).
- The administrator's System health and Agent executions screens show Gemini latency, tokens, errors and per-run usage.

## 10. Hardening before real users (mode B)

- Implement single sign-on (Identity-Aware Proxy or the TCS identity provider) and set `NODE_ENV=production`; demo accounts are then refused.
- Restrict `nccom-api` ingress to internal traffic and route `nccom-web` egress through a VPC connector, so the API is not reachable from the internet.
- Use private IP for Cloud SQL, point routing at a TCS-hosted OSRM server, and complete the items in [SECURITY.md](SECURITY.md) and [docs/DEPLOYMENT_READINESS.md](docs/DEPLOYMENT_READINESS.md).

## Environment variables

The complete list with meanings is in [ENVIRONMENT_CONFIGURATION.md](ENVIRONMENT_CONFIGURATION.md); provider choices in [AI_PROVIDER_CONFIGURATION.md](AI_PROVIDER_CONFIGURATION.md).
