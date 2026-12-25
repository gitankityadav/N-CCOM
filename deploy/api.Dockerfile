# NCCOM API (FastAPI) for Cloud Run. Build from the repository root:
#   gcloud builds submit --config deploy/cloudbuild.yaml   (or: docker build -f deploy/api.Dockerfile .)
# Configuration comes only from environment variables and Secret Manager; no .env is copied into the image.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONUTF8=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app

COPY backend/requirements.txt backend/requirements.txt
RUN pip install -r backend/requirements.txt

# The API reads shared/access-policy.json (roles, screens, agents, approvals) relative to the repository root.
COPY shared/ shared/
COPY backend/ backend/

RUN useradd --system --uid 10001 nccom && chown -R nccom /app
USER nccom
WORKDIR /app/backend

# Cloud Run sets PORT. Migrations are applied by a separate job (see DEPLOYMENT_HANDOVER.md), not at startup.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080} --no-server-header --proxy-headers"]
