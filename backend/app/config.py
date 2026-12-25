"""Shared application settings loaded from the repository root .env file."""
from functools import lru_cache
from ipaddress import ip_address
from pathlib import Path
from typing import Literal
from urllib.parse import quote, unquote, urlparse

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


def _database_url_host(host: str) -> str:
    try:
        address = ip_address(host)
    except ValueError:
        return host
    if address.version == 6:
        return f"[{host.replace('%', '%25')}]"
    return host


class Settings(BaseSettings):
    database_url: str = ""
    db_host: str = ""
    db_port: int = 0
    db_name: str = ""
    db_user: str = ""
    db_password: str = ""
    pgsslmode: str = ""
    backend_host: str = ""
    backend_port: int = 0
    frontend_host: str = ""
    frontend_port: int = 0
    vite_api_url: str = ""
    cors_origins: str = ""
    carecompass_session_secret: str = ""
    # Local demo sign-in: auto (only with the isolated local database), enabled or disabled.
    # Always off, and a startup error if requested, when NODE_ENV=production.
    carecompass_demo_accounts: str = "auto"
    # Optional path to the hashed demo-account file; defaults to .local/auth/demo-accounts.json.
    carecompass_demo_accounts_file: str = ""
    carecompass_local_database_only: bool = True
    carecompass_enable_automation_scheduler: bool = False
    carecompass_enable_patient_simulator: bool = False
    node_env: str = "development"
    openai_api_key: str = ""
    openai_model: str = "gpt-4.1-mini"
    carecompass_enable_gemini: bool = False
    carecompass_h1_mode: Literal["vertex", "mock"] = "vertex"
    google_genai_use_vertexai: bool = False
    google_cloud_project: str = ""
    google_cloud_location: str = ""
    gemini_api_key: str = ""
    # Optional Vertex AI express-mode key from the Vertex project. Blank falls back to GEMINI_API_KEY.
    vertex_api_key: str = ""
    gemini_model: str = ""
    # Optional cheaper model for agents whose reasoning task is simple ("light" tier). Blank uses GEMINI_MODEL.
    gemini_model_light: str = ""
    # Optional prices in USD per million tokens, used only to estimate cost. 0 means "unknown", never a guess.
    gemini_price_input_per_mtok: float = 0.0
    gemini_price_output_per_mtok: float = 0.0
    # Command-platform reasoning budget (process-wide) and session controls.
    carecompass_ai_max_calls_per_minute: int = 20
    carecompass_ai_timeout_seconds: int = 30
    carecompass_session_hours: int = 8
    carecompass_weather_provider: Literal["open-meteo", "disabled"] = "open-meteo"
    # Road routing: osrm sends only hub and city-centre coordinates to the OSRM service; estimate stays offline.
    carecompass_routing_provider: Literal["osrm", "estimate"] = "estimate"
    carecompass_osrm_url: str = "https://router.project-osrm.org"
    carecompass_max_body_bytes: int = 1_000_000
    sarah_copilot_idle_ttl_minutes: int = 0
    sarah_copilot_absolute_ttl_hours: int = 0
    sarah_copilot_max_messages: int = 0
    sarah_copilot_max_context_chars: int = 0

    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env", env_file_encoding="utf-8", extra="ignore",
        case_sensitive=False, hide_input_in_errors=True,
    )

    @model_validator(mode="after")
    def require_database_settings(self):
        missing_db = [name for name, value in (
            ("DB_HOST", self.db_host), ("DB_PORT", self.db_port),
            ("DB_NAME", self.db_name), ("DB_USER", self.db_user),
            ("DB_PASSWORD", self.db_password),
        ) if not value]
        if missing_db:
            raise ValueError("Missing required environment variable(s): " + ", ".join(missing_db))
        explicit_database_url = bool(self.database_url.strip())
        if not explicit_database_url:
            self.database_url = (
                f"postgresql://{quote(self.db_user, safe='')}:{quote(self.db_password, safe='')}"
                f"@{_database_url_host(self.db_host)}:{self.db_port}/{quote(self.db_name, safe='')}"
            )
        else:
            self.database_url = self.database_url.strip()
            error = "DATABASE_URL must be a PostgreSQL URL matching DB_HOST, DB_PORT, DB_NAME, DB_USER and DB_PASSWORD."
            try:
                database = urlparse(self.database_url)
                matches = (
                    database.scheme in {"postgres", "postgresql"}
                    and database.hostname == self.db_host
                    and (database.port if database.port is not None else 5432) == self.db_port
                    and unquote(database.path[1:]) == self.db_name
                    and unquote(database.username or "") == self.db_user
                    and unquote(database.password or "") == self.db_password
                )
            except (ValueError, UnicodeDecodeError):
                matches = False
            if not matches:
                raise ValueError(error)
        required = {
            "BACKEND_HOST": self.backend_host, "BACKEND_PORT": self.backend_port,
            "FRONTEND_HOST": self.frontend_host, "FRONTEND_PORT": self.frontend_port,
            "PGSSLMODE": self.pgsslmode,
            "CARECOMPASS_SESSION_SECRET": self.carecompass_session_secret,
        }
        missing = [key for key, value in required.items() if not value]
        if missing:
            raise ValueError("Missing required environment variable(s): " + ", ".join(missing))
        if self.db_password.startswith("replace-with-"):
            raise ValueError("DB_PASSWORD still contains the .env.example placeholder; set a local secret in root .env.")
        if self.carecompass_session_secret.startswith("replace-with-"):
            raise ValueError("CARECOMPASS_SESSION_SECRET still contains the .env.example placeholder; set a local secret in root .env.")
        if self.carecompass_h1_mode == "mock" and (
            self.node_env.lower() == "production"
            or not self.carecompass_local_database_only
            or not self.is_configured_local_database
        ):
            raise ValueError("CARECOMPASS_H1_MODE=mock is allowed only with an isolated local database outside production.")
        for name, value in (("DB_PORT", self.db_port), ("BACKEND_PORT", self.backend_port), ("FRONTEND_PORT", self.frontend_port)):
            if not 1 <= value <= 65535:
                raise ValueError(f"{name} must be an integer between 1 and 65535.")
        for name, value in (("SARAH_COPILOT_IDLE_TTL_MINUTES", self.sarah_copilot_idle_ttl_minutes),
                            ("SARAH_COPILOT_ABSOLUTE_TTL_HOURS", self.sarah_copilot_absolute_ttl_hours),
                            ("SARAH_COPILOT_MAX_MESSAGES", self.sarah_copilot_max_messages),
                            ("SARAH_COPILOT_MAX_CONTEXT_CHARS", self.sarah_copilot_max_context_chars)):
            if value <= 0:
                raise ValueError(f"{name} must be a positive integer.")
        if self.sarah_copilot_idle_ttl_minutes >= self.sarah_copilot_absolute_ttl_hours * 60:
            raise ValueError("SARAH_COPILOT_IDLE_TTL_MINUTES must be less than SARAH_COPILOT_ABSOLUTE_TTL_HOURS.")
        if self.sarah_copilot_max_messages < 2 or self.sarah_copilot_max_messages % 2:
            raise ValueError("SARAH_COPILOT_MAX_MESSAGES must be a positive even number.")
        return self

    @property
    def allowed_origins(self) -> list[str]:
        configured = [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]
        configured.append(f"http://{self.frontend_host}:{self.frontend_port}")
        if self.frontend_host in {"localhost", "127.0.0.1"}:
            configured.extend((f"http://localhost:{self.frontend_port}", f"http://127.0.0.1:{self.frontend_port}"))
        return list(dict.fromkeys(configured))

    @property
    def database(self):
        return urlparse(self.database_url)

    @property
    def vertex_ai_configured(self) -> bool:
        return self.google_genai_use_vertexai and self.vertex_mode != "none"

    @property
    def vertex_mode(self) -> str:
        """adc: project + location with the runtime identity. express: Vertex AI express mode with an API key."""
        if self.google_cloud_project.strip() and self.google_cloud_location.strip():
            return "adc"
        return "express" if self.vertex_express_key else "none"

    @property
    def vertex_express_key(self) -> str:
        return self.vertex_api_key.strip() or self.gemini_api_key.strip()

    @property
    def gemini_provider_configured(self) -> bool:
        if not self.gemini_model.strip():
            return False
        if self.google_genai_use_vertexai:
            return self.vertex_ai_configured
        return bool(self.gemini_api_key.strip())

    @property
    def gemini_provider_name(self) -> str:
        return "vertex" if self.google_genai_use_vertexai else "developer_api"

    @property
    def gemini_enabled_for_local(self) -> bool:
        if not self.carecompass_enable_gemini or not self.gemini_provider_configured:
            return False
        if self.carecompass_local_database_only:
            return self.node_env.lower() != "production" and self.is_configured_local_database
        return True

    @property
    def is_configured_local_database(self) -> bool:
        db = self.database
        return (
            db.hostname in {"127.0.0.1", "localhost", "::1"}
            and db.hostname == self.db_host
            and db.port == self.db_port
            and db.path.lstrip("/") == self.db_name
        )


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    if settings.carecompass_local_database_only and not settings.is_configured_local_database:
        raise RuntimeError("DATABASE_URL must match DB_HOST, DB_PORT and DB_NAME while CARECOMPASS_LOCAL_DATABASE_ONLY=true.")
    return settings
