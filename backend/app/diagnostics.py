"""Sanitized, short-lived diagnostics for the local H6 request path."""
from datetime import datetime, timezone
import logging
import sys
import time


_DIAGNOSTIC_LOGGER_NAME = "care_compass.h6.diagnostics"
_DIAGNOSTIC_HANDLER_MARKER = "_care_compass_h6_diagnostic_handler"


def _diagnostic_logger() -> logging.Logger:
    logger = logging.getLogger(_DIAGNOSTIC_LOGGER_NAME)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    if not any(getattr(handler, _DIAGNOSTIC_HANDLER_MARKER, False) for handler in logger.handlers):
        handler = logging.StreamHandler(sys.stdout)
        handler.setLevel(logging.INFO)
        handler.setFormatter(logging.Formatter("%(message)s"))
        setattr(handler, _DIAGNOSTIC_HANDLER_MARKER, True)
        logger.addHandler(handler)
    return logger


def log_stage(
    _logger: logging.Logger,
    request_id: str,
    stage: str,
    event: str,
    *,
    started_at: float | None = None,
    http_status: int | None = None,
    error_category: str | None = None,
    error_code: str | None = None,
) -> None:
    """Log timing metadata only; callers must pass fixed, non-sensitive labels."""
    timestamp = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
    duration = None if started_at is None else round((time.perf_counter() - started_at) * 1000, 1)
    _diagnostic_logger().info(
        "h6_diagnostic request_id=%s stage=%s event=%s timestamp_utc=%s "
        "duration_ms=%s http_status=%s error_category=%s error_code=%s",
        request_id,
        stage,
        event,
        timestamp,
        duration if duration is not None else "none",
        http_status if http_status is not None else "none",
        error_category or "none",
        error_code or "none",
    )


def safe_error_fields(exc: Exception) -> tuple[int | None, str, str]:
    """Map provider exceptions to a small allowlist; never inspect exception text."""
    status: int | None = None
    for value in (
        getattr(exc, "code", None),
        getattr(exc, "status_code", None),
        getattr(getattr(exc, "response", None), "status_code", None),
    ):
        try:
            candidate = int(value)
        except (TypeError, ValueError):
            continue
        if 100 <= candidate <= 599:
            status = candidate
            break

    name = type(exc).__name__.lower()
    provider_status = str(getattr(exc, "status", "") or "").upper()
    if "ratelimited" in name:
        return status, "rate_limit", f"http_{status}" if status else "rate_limited"
    if "timedout" in name:
        return status, "timeout", f"http_{status}" if status else "request_timeout"
    if "authorization" in name:
        return status, "authentication", f"http_{status}" if status else "authorization_error"
    if "configuration" in name:
        return status, "configuration", f"http_{status}" if status else "configuration_error"
    if status == 429 or provider_status == "RESOURCE_EXHAUSTED":
        return status, "rate_limit", f"http_{status}" if status else "resource_exhausted"
    if status in {408, 504} or provider_status == "DEADLINE_EXCEEDED" or "timeout" in name:
        return status, "timeout", f"http_{status}" if status else "request_timeout"
    if status in {401, 403} or provider_status == "PERMISSION_DENIED":
        return status, "authentication", f"http_{status}" if status else "permission_denied"
    if status in {400, 404} or provider_status in {"INVALID_ARGUMENT", "NOT_FOUND"}:
        return status, "configuration", f"http_{status}" if status else provider_status.lower()
    if status in {500, 502, 503} or provider_status in {"INTERNAL", "UNAVAILABLE"}:
        return status, "provider_unavailable", f"http_{status}" if status else provider_status.lower()
    if "connect" in name:
        return status, "network_connect", "connect_error"
    if "gemini" in name and "error" in name:
        return status, "provider_error", "provider_exception"
    return status, "internal_error", "unexpected_exception"
