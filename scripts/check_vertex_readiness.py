"""Network-free Vertex readiness diagnostic; never prints credential values."""
from __future__ import annotations

import os
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))


def _settings():
    try:
        from app.config import Settings

        return Settings()
    except Exception:
        return None


def _adc_credential_file() -> Path | None:
    explicit = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS", "").strip()
    if explicit:
        return Path(explicit).expanduser()
    appdata = os.environ.get("APPDATA", "").strip()
    if appdata:
        return Path(appdata) / "gcloud" / "application_default_credentials.json"
    xdg = os.environ.get("XDG_CONFIG_HOME", "").strip()
    base = Path(xdg).expanduser() if xdg else Path.home() / ".config"
    return base / "gcloud" / "application_default_credentials.json"


def _check_adc() -> tuple[str, Path | None]:
    path = _adc_credential_file()
    if path is None or not path.is_file():
        return "MISSING", path
    try:
        import google.auth

        google.auth.load_credentials_from_file(
            str(path), scopes=["https://www.googleapis.com/auth/cloud-platform"]
        )
        return "AVAILABLE (credential file parsed; not refreshed)", path
    except Exception as exc:
        return "INVALID (" + type(exc).__name__ + ")", path


def main() -> int:
    settings = _settings()
    enabled = getattr(settings, "carecompass_enable_gemini", None)
    vertex_mode = getattr(settings, "google_genai_use_vertexai", None)
    project = bool((getattr(settings, "google_cloud_project", "") or "").strip())
    location = bool((getattr(settings, "google_cloud_location", "") or "").strip())
    model = bool((getattr(settings, "gemini_model", "") or "").strip())
    production = (getattr(settings, "node_env", "development") or "development").casefold() == "production"
    adc_status, _ = _check_adc()

    print("Vertex provider readiness (network-free)")
    print("Application settings: " + ("LOADED" if settings else "INVALID OR UNAVAILABLE"))
    print("Gemini feature: " + ("ENABLED" if enabled is True else "DISABLED" if enabled is False else "UNVERIFIED"))
    print("Vertex mode: " + ("ENABLED" if vertex_mode is True else "DISABLED" if vertex_mode is False else "UNVERIFIED"))
    print("Project configured: " + ("YES" if project else "NO"))
    print("Location configured: " + ("YES" if location else "NO"))
    print("Model configured: " + ("YES" if model else "NO"))
    print("Local ADC: " + adc_status)
    print("Vertex API, billing, IAM: NOT CHECKED (no network request made)")

    if not settings:
        init_status = "NOT ATTEMPTED (application settings invalid)"
    elif not enabled or not vertex_mode:
        init_status = "NOT ATTEMPTED (Gemini or Vertex mode disabled)"
    elif not project or not location or not model:
        init_status = "NOT ATTEMPTED (required Vertex configuration missing)"
    elif production:
        init_status = "DEFERRED (production runtime identity is supplied by Cloud Run)"
    elif not adc_status.startswith("AVAILABLE"):
        init_status = "NOT ATTEMPTED (local ADC unavailable)"
    else:
        client = None
        try:
            from app.gemini_provider import initialize_vertex_client

            client = initialize_vertex_client(
                project=settings.google_cloud_project,
                location=settings.google_cloud_location,
                model=settings.gemini_model,
            )
            init_status = "SUCCESS (SDK client constructed; no inference request made)"
        except Exception as exc:
            init_status = "FAILED (" + type(exc).__name__ + ")"
        finally:
            if client is not None:
                try:
                    client.close()
                except Exception:
                    pass
    print("Provider initialization: " + init_status)
    if enabled is True and vertex_mode is not True:
        print("Action: set GOOGLE_GENAI_USE_VERTEXAI only after the approved environment is configured.")
    elif enabled is True and not (project and location and model):
        print("Action: supply the approved project, inference location, and model in the existing variables.")
    elif enabled is True and not production and not adc_status.startswith("AVAILABLE"):
        print("Action: configure approved local ADC; no service-account key is required by the application.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
