"""Vertex AI Gemini adapter with backend-controlled function calling and ADC."""
from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import logging
import json
import re
import ssl
import time
from typing import Any
from urllib.parse import urlparse

from app.copilot_context import validate_registered_tool_call
from app.diagnostics import log_stage, safe_error_fields


MAX_TOOL_ROUNDS = 4
MAX_TOOL_CALLS = 8
REQUEST_TIMEOUT_MS = 30_000
# Gemini 3 models count thinking tokens against this limit, so a small cap returns empty JSON.
STRUCTURED_MAX_OUTPUT_TOKENS = 4096
MAX_TRANSIENT_RETRIES = 2
RETRYABLE_HTTP_STATUS_CODES = {408, 429, 500, 502, 503, 504}
RETRY_BASE_DELAY_SECONDS = 0.5
RETRY_MAX_DELAY_SECONDS = 1.0
MAX_RATE_LIMIT_RETRY_AFTER_SECONDS = 2.0
SAFE_PROVIDER_STATUSES = {
    "RESOURCE_EXHAUSTED", "DEADLINE_EXCEEDED", "UNAVAILABLE", "INTERNAL",
    "INVALID_ARGUMENT", "PERMISSION_DENIED", "NOT_FOUND",
}
log = logging.getLogger(__name__)


class GeminiProviderError(Exception):
    """Safe provider failure; never includes a key, prompt, or response body."""


class GeminiRateLimited(GeminiProviderError):
    def __init__(self, message: str, *, retry_after_seconds: float | None = None):
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


class GeminiTimedOut(GeminiProviderError):
    pass


class GeminiAuthorizationError(GeminiProviderError):
    pass


class GeminiConfigurationError(GeminiProviderError):
    pass


class GeminiInvalidResponse(GeminiProviderError):
    """Provider response was empty or not in the requested structured format."""


def _schema_for_gemini(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: _schema_for_gemini(item)
            for key, item in value.items()
            if key != "additionalProperties"
        }
    if isinstance(value, list):
        return [_schema_for_gemini(item) for item in value]
    return value


def _tool_declarations(types: Any, tools: list[dict[str, Any]]) -> list[Any]:
    declarations = []
    for item in tools:
        function = item.get("function") or {}
        declarations.append(types.FunctionDeclaration(
            name=function["name"],
            description=function.get("description", ""),
            parameters_json_schema=_schema_for_gemini(function.get("parameters", {})),
        ))
    return [types.Tool(function_declarations=declarations)] if declarations else []


def _history_content(types: Any, messages: list[dict[str, str]]) -> list[Any]:
    contents = []
    saw_user = False
    for item in messages:
        role = "model" if item.get("role") == "assistant" else "user"
        if role == "model" and not saw_user:
            continue
        if role == "user":
            saw_user = True
        contents.append(types.Content(
            role=role,
            parts=[types.Part.from_text(text=item.get("content", ""))],
        ))
    return contents


def _function_response_part(types: Any, call: Any, name: str, result: Any) -> Any:
    """Echo the provider's call id, which Gemini 3 requires to match a response to its call."""
    part = types.Part.from_function_response(name=name, response={"result": result})
    call_id = getattr(call, "id", None)
    function_response = getattr(part, "function_response", None)
    if isinstance(call_id, str) and call_id and function_response is not None:
        function_response.id = call_id
    return part


def _candidate_content(response: Any) -> Any:
    candidates = getattr(response, "candidates", None) or []
    if candidates and getattr(candidates[0], "content", None) is not None:
        return candidates[0].content
    return None


def _load_sdk() -> tuple[Any, Any]:
    from google import genai
    from google.genai import types
    return genai, types


def _http_status(exc: Exception) -> int | None:
    for value in (getattr(exc, "code", None), getattr(exc, "status_code", None),
                  getattr(getattr(exc, "response", None), "status_code", None)):
        try:
            status = int(value)
        except (TypeError, ValueError):
            continue
        if 100 <= status <= 599:
            return status
    return None


def _safe_provider_status(exc: Exception) -> str:
    value = str(getattr(exc, "status", "") or "").upper()
    return value if value in SAFE_PROVIDER_STATUSES else "unspecified"


def _retry_after_seconds(exc: Exception) -> float | None:
    response = getattr(exc, "response", None)
    headers = getattr(response, "headers", None)
    try:
        value = headers.get("Retry-After") if headers is not None else None
    except Exception:
        value = None
    if value is None:
        return None
    try:
        return max(0.0, float(value))
    except (TypeError, ValueError):
        try:
            target = parsedate_to_datetime(str(value))
            if target.tzinfo is None:
                target = target.replace(tzinfo=timezone.utc)
            return max(0.0, (target - datetime.now(timezone.utc)).total_seconds())
        except (TypeError, ValueError, OverflowError):
            return None


def _safe_cause_chain(exc: Exception) -> str:
    entries = []
    current: BaseException | None = exc
    seen: set[int] = set()
    while current is not None and id(current) not in seen and len(entries) < 5:
        seen.add(id(current))
        details = [type(current).__name__]
        for attr in ("errno", "winerror", "socket_error", "code"):
            value = getattr(current, attr, None)
            if isinstance(value, int) and not isinstance(value, bool):
                details.append(f"{attr}={value}")
        message = str(current)
        message = re.sub(r"(?i)bearer\s+\S+", "Bearer [REDACTED]", message)
        message = re.sub(r"AIza[0-9A-Za-z_-]{20,}", "[REDACTED]", message)
        message = re.sub(r"\beyJ[A-Za-z0-9_-]*\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b", "[REDACTED]", message)
        message = re.sub(r"https?://\S+", "[URL REDACTED]", message)
        message = re.sub(r"(?i)(authorization|api[_ -]?key|token|password|secret)\s*[:=]\s*\S+", r"\1=[REDACTED]", message)
        message = re.sub(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b", "[EMAIL REDACTED]", message)
        message = re.sub(r"\b(?:\+?\d[\d ().-]{7,}\d)\b", "[NUMBER REDACTED]", message)
        message = re.sub(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", "[ADDRESS REDACTED]", message)
        message = re.sub(r"\b(?:[0-9A-Fa-f]{1,4}:){2,}[0-9A-Fa-f:]*\b", "[ADDRESS REDACTED]", message)
        message = re.sub(r"[A-Za-z]:\\[^\s]+", "[PATH REDACTED]", message)
        message = re.sub(r"\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+)+\b", "[NAME REDACTED]", message)
        message = re.sub(r"(?i)(prompt|contents?|request body|input text)\s*[:=].*$", r"\1=[REDACTED]", message)
        message = re.sub(r"\s+", " ", message).strip()[:240]
        if message:
            details.append(f"message={message}")
        entries.append(" ".join(details))
        current = current.__cause__ or current.__context__
    return " <- ".join(entries)


def _safe_transport_settings(client: Any) -> tuple[str, bool, Any, bool]:
    api_client = getattr(client, "_api_client", None)
    options = getattr(api_client, "_http_options", None)
    http_client = getattr(api_client, "_httpx_client", None)
    parsed = urlparse(str(getattr(options, "base_url", "")))
    endpoint_host = parsed.hostname if parsed.hostname in {"aiplatform.googleapis.com", "generativelanguage.googleapis.com"} else "unrecognized"
    verify = getattr(http_client, "_verify", True)
    tls_verified = verify is not False
    if hasattr(verify, "verify_mode"):
        tls_verified = verify.verify_mode != ssl.CERT_NONE
    proxy_configured = bool(getattr(http_client, "_mounts", {})) or bool(getattr(http_client, "_proxy", None))
    return endpoint_host, tls_verified, getattr(options, "timeout", None), proxy_configured


def _raise_safe_provider_error(
    exc: Exception,
    client: Any = None,
    provider: str = "Vertex",
    diagnostic_request_id: str | None = None,
) -> None:
    name = type(exc).__name__.lower()
    status = _http_status(exc)
    provider_status = _safe_provider_status(exc)
    retry_after = _retry_after_seconds(exc)
    if diagnostic_request_id is not None:
        # The correlated H6 stage log below records only allowlisted status/category
        # metadata. Do not emit the older generic transport diagnostic for it.
        pass
    elif "connecterror" in name and client is not None:
        endpoint, tls_verified, timeout, proxy_configured = _safe_transport_settings(client)
        log.warning(
            "Gemini connection failure cause_chain=%s endpoint_host=%s tls_verified=%s "
            "timeout_ms=%s proxy_configured=%s trust_env=%s",
            _safe_cause_chain(exc), endpoint, tls_verified, timeout, proxy_configured,
            bool(getattr(getattr(getattr(client, "_api_client", None), "_httpx_client", None), "_trust_env", False)),
        )
    else:
        category = (
            "rate_or_quota_limit" if status == 429 or provider_status == "RESOURCE_EXHAUSTED"
            else "deadline_exceeded" if status in {408, 504} or provider_status == "DEADLINE_EXCEEDED"
            else "temporarily_unavailable" if status == 503 or provider_status == "UNAVAILABLE"
            else "provider_error"
        )
        log.warning(
            "Gemini provider unavailable exception_class=%s status_code=%s provider_status=%s "
            "category=%s retry_after_seconds=%s",
            type(exc).__name__, status or "unavailable", provider_status, category,
            round(retry_after, 1) if retry_after is not None else "unspecified",
        )
    if "timeout" in name or isinstance(exc, TimeoutError) or status in {408, 504} or provider_status == "DEADLINE_EXCEEDED":
        raise GeminiTimedOut("Gemini did not finish before its request deadline. Please try again shortly.") from None
    if status in {401, 403} or "credential" in name or "authentication" in name:
        if provider == "Vertex":
            message = "Vertex authentication or permission was denied. Check the environment identity and required access."
        else:
            message = "Gemini Developer API authentication was denied. Check the server-side API key and API access."
        raise GeminiAuthorizationError(message) from None
    if status in {400, 404}:
        if provider == "Vertex":
            message = "Vertex rejected the configured model, project, or location. Verify approved provider settings."
        else:
            message = "Gemini Developer API rejected the configured model or request. Verify the model and API access."
        raise GeminiConfigurationError(message) from None
    if status == 429 or provider_status == "RESOURCE_EXHAUSTED" or "ratelimit" in name or "resourceexhausted" in name:
        raise GeminiRateLimited(
            "Gemini is rate-limited or its current quota is exhausted. Wait before trying again.",
            retry_after_seconds=retry_after,
        ) from None
    raise GeminiProviderError("Gemini is unavailable or returned an invalid response.") from None


def _generate_content_with_retry(
    client: Any, *, model: str, contents: Any, config: Any, max_retries: int,
) -> Any:
    retry_limit = min(max(0, int(max_retries)), MAX_TRANSIENT_RETRIES)
    for attempt in range(retry_limit + 1):
        try:
            return client.models.generate_content(model=model, contents=contents, config=config)
        except Exception as exc:
            status = _http_status(exc)
            retry_after = _retry_after_seconds(exc)
            should_retry = status in RETRYABLE_HTTP_STATUS_CODES and attempt < retry_limit
            if status == 429:
                # Do not duplicate requests for quota exhaustion unless the provider
                # explicitly gives a short wait window; never sleep through long limits.
                should_retry = (
                    should_retry and attempt < 1 and retry_after is not None
                    and retry_after <= MAX_RATE_LIMIT_RETRY_AFTER_SECONDS
                )
            if not should_retry:
                raise
            delay = retry_after if status == 429 else min(
                RETRY_BASE_DELAY_SECONDS * (2 ** attempt), RETRY_MAX_DELAY_SECONDS,
            )
            time.sleep(delay)
    raise AssertionError("unreachable")


def _http_options(types: Any, *, timeout_ms: int = REQUEST_TIMEOUT_MS) -> Any:
    return types.HttpOptions(
        timeout=timeout_ms,
        retry_options=types.HttpRetryOptions(attempts=1),
    )


def provider_api_key(settings: Any) -> str:
    """The API key for the selected provider. Vertex uses VERTEX_API_KEY when set (express mode in the Vertex
    project), otherwise GEMINI_API_KEY; the Developer API always uses GEMINI_API_KEY."""
    developer = (getattr(settings, "gemini_api_key", "") or "").strip()
    if getattr(settings, "google_genai_use_vertexai", False):
        return (getattr(settings, "vertex_api_key", "") or "").strip() or developer
    return developer


def initialize_vertex_client(
    *, project: str, location: str, model: str, request_timeout_ms: int = REQUEST_TIMEOUT_MS,
    diagnostic_request_id: str | None = None, api_key: str = "",
) -> Any:
    """Construct a Vertex AI client; this makes no API request.

    With a project and location it uses ADC (the runtime identity). Without them, an API key
    selects Vertex AI express mode, which bills the key's own Google Cloud project.
    """
    express = not (project.strip() and location.strip()) and bool(api_key.strip())
    if not express and (not project.strip() or not location.strip()):
        raise GeminiConfigurationError("Vertex project and location (or an express-mode API key) are not configured.")
    if not model.strip():
        raise GeminiConfigurationError("Gemini model is not configured.")
    try:
        genai, types = _load_sdk()
    except ImportError:
        raise GeminiProviderError("The Gemini SDK is not installed.") from None
    try:
        if express:
            return genai.Client(vertexai=True, api_key=api_key,
                                http_options=_http_options(types, timeout_ms=request_timeout_ms))
        return genai.Client(
            enterprise=True,
            project=project,
            location=location,
            http_options=_http_options(types, timeout_ms=request_timeout_ms),
        )
    except Exception as exc:
        _raise_safe_provider_error(exc, diagnostic_request_id=diagnostic_request_id)


def initialize_developer_client(
    *, api_key: str, model: str, request_timeout_ms: int = REQUEST_TIMEOUT_MS,
    diagnostic_request_id: str | None = None,
) -> Any:
    """Construct a Gemini Developer API client without making a network request."""
    if not api_key.strip():
        raise GeminiConfigurationError("Gemini Developer API key is not configured.")
    if not model.strip():
        raise GeminiConfigurationError("Gemini model is not configured.")
    try:
        genai, types = _load_sdk()
    except ImportError:
        raise GeminiProviderError("The Gemini SDK is not installed.") from None
    try:
        return genai.Client(api_key=api_key, http_options=_http_options(types, timeout_ms=request_timeout_ms))
    except Exception as exc:
        _raise_safe_provider_error(
            exc, provider="Gemini Developer API", diagnostic_request_id=diagnostic_request_id,
        )


def initialize_gemini_client(
    *, use_vertexai: bool, api_key: str, project: str, location: str, model: str,
    request_timeout_ms: int = REQUEST_TIMEOUT_MS, diagnostic_request_id: str | None = None,
) -> Any:
    """Select exactly one provider from the centralized application setting."""
    if use_vertexai:
        return initialize_vertex_client(project=project, location=location, model=model, api_key=api_key,
                                        request_timeout_ms=request_timeout_ms,
                                        diagnostic_request_id=diagnostic_request_id)
    return initialize_developer_client(
        api_key=api_key, model=model, request_timeout_ms=request_timeout_ms,
        diagnostic_request_id=diagnostic_request_id,
    )


def generate_structured(
    *,
    project: str,
    location: str,
    model: str,
    system_instruction: str,
    prompt: str,
    response_schema: dict[str, Any],
    request_timeout_ms: int = REQUEST_TIMEOUT_MS,
    max_transient_retries: int = 1,
    max_output_tokens: int = STRUCTURED_MAX_OUTPUT_TOKENS,
    use_vertexai: bool = True,
    api_key: str = "",
    on_usage: Callable[[dict[str, int | None]], None] | None = None,
) -> str:
    """Call Gemini (Vertex by default) with a JSON response schema and bounded transport retries."""
    provider = "Vertex" if use_vertexai else "Gemini Developer API"
    if use_vertexai:
        client = initialize_vertex_client(
            project=project,
            location=location,
            model=model,
            api_key=api_key,
            request_timeout_ms=request_timeout_ms,
        )
    else:
        client = initialize_developer_client(
            api_key=api_key, model=model, request_timeout_ms=request_timeout_ms,
        )
    try:
        _, types = _load_sdk()
        config = types.GenerateContentConfig(
            system_instruction=system_instruction,
            response_mime_type="application/json",
            response_schema=_schema_for_gemini(response_schema),
            temperature=0,
            max_output_tokens=max_output_tokens,
        )
        response = _generate_content_with_retry(
            client,
            model=model,
            contents=prompt,
            config=config,
            max_retries=max_transient_retries,
        )
        usage = getattr(response, "usage_metadata", None)
        if on_usage is not None:
            # Thinking tokens are billed as output but reported separately by Gemini 2.5 and later.
            on_usage({"input_tokens": getattr(usage, "prompt_token_count", None),
                      "output_tokens": getattr(usage, "candidates_token_count", None),
                      "thinking_tokens": getattr(usage, "thoughts_token_count", None)})
        text = getattr(response, "text", None)
        if not isinstance(text, str) or not text.strip():
            raise GeminiInvalidResponse("Gemini returned an empty structured response.")
        return text.strip()
    except GeminiProviderError:
        raise
    except Exception as exc:
        _raise_safe_provider_error(exc, client, provider)
    finally:
        try:
            client.close()
        except Exception:
            pass


def generate_with_tools(
    *,
    project: str = "",
    location: str = "",
    use_vertexai: bool = True,
    api_key: str = "",
    model: str,
    system_instruction: str,
    messages: list[dict[str, str]],
    tools: list[dict[str, Any]],
    tool_executor: Callable[[str, dict[str, Any]], tuple[Any, str]],
    request_timeout_ms: int = REQUEST_TIMEOUT_MS,
    max_transient_retries: int = MAX_TRANSIENT_RETRIES,
    max_output_tokens: int = 1200,
    diagnostic_request_id: str | None = None,
) -> tuple[str, list[str]]:
    """Generate a response and run only the backend-declared tools, under a fixed budget."""
    provider = "Vertex" if use_vertexai else "Gemini Developer API"
    initialization_started = time.perf_counter()
    if diagnostic_request_id:
        log_stage(log, diagnostic_request_id, "provider_initialization", "start")
    try:
        client = initialize_gemini_client(
            use_vertexai=use_vertexai, api_key=api_key, project=project,
            location=location, model=model, request_timeout_ms=request_timeout_ms,
            diagnostic_request_id=diagnostic_request_id,
        )
    except Exception as exc:
        if diagnostic_request_id:
            status, category, code = safe_error_fields(exc)
            log_stage(
                log, diagnostic_request_id, "provider_initialization", "end",
                started_at=initialization_started, http_status=status,
                error_category=category, error_code=code,
            )
        raise
    if diagnostic_request_id:
        log_stage(log, diagnostic_request_id, "provider_initialization", "end",
                  started_at=initialization_started)
    _, types = _load_sdk()

    preparation_started = time.perf_counter()
    if diagnostic_request_id:
        log_stage(log, diagnostic_request_id, "provider_request_preparation", "start")
    try:
        contents = _history_content(types, messages)
        config = types.GenerateContentConfig(
            system_instruction=system_instruction,
            tools=_tool_declarations(types, tools),
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            temperature=0.2,
            max_output_tokens=max_output_tokens,
        )
    except Exception as exc:
        if diagnostic_request_id:
            status, category, code = safe_error_fields(exc)
            log_stage(
                log, diagnostic_request_id, "provider_request_preparation", "end",
                started_at=preparation_started, http_status=status,
                error_category=category, error_code=code,
            )
        try:
            client.close()
        except Exception:
            pass
        _raise_safe_provider_error(exc, diagnostic_request_id=diagnostic_request_id)
    if diagnostic_request_id:
        log_stage(log, diagnostic_request_id, "provider_request_preparation", "end",
                  started_at=preparation_started)
    invoked: list[str] = []
    total_tool_calls = 0
    seen_calls: set[tuple[str, str]] = set()
    registered_tools = tools
    try:
        for _ in range(MAX_TOOL_ROUNDS):
            request_started = time.perf_counter()
            if diagnostic_request_id:
                log_stage(log, diagnostic_request_id, "outbound_gemini_request", "start")
            try:
                response = _generate_content_with_retry(
                    client, model=model, contents=contents, config=config,
                    max_retries=max_transient_retries,
                )
            except Exception as exc:
                if diagnostic_request_id:
                    status, category, code = safe_error_fields(exc)
                    log_stage(
                        log, diagnostic_request_id, "outbound_gemini_request", "end",
                        started_at=request_started, http_status=status,
                        error_category=category, error_code=code,
                    )
                _raise_safe_provider_error(
                    exc, client, provider, diagnostic_request_id=diagnostic_request_id,
                )
            if diagnostic_request_id:
                log_stage(log, diagnostic_request_id, "outbound_gemini_request", "end",
                          started_at=request_started, http_status=200)

            parsing_started = time.perf_counter()
            if diagnostic_request_id:
                log_stage(log, diagnostic_request_id, "provider_response_parsing", "start")
            try:
                function_calls = getattr(response, "function_calls", None) or []
                if not function_calls:
                    answer = getattr(response, "text", None)
                    if isinstance(answer, str) and answer.strip():
                        if diagnostic_request_id:
                            log_stage(log, diagnostic_request_id, "provider_response_parsing", "end",
                                      started_at=parsing_started, http_status=200)
                        return answer.strip(), invoked
                    raise GeminiProviderError("Gemini returned neither text nor a tool call.")

                model_content = _candidate_content(response)
                if model_content is None:
                    raise GeminiProviderError("Gemini returned an invalid tool-call response.")
            except Exception as exc:
                if diagnostic_request_id:
                    status, category, code = safe_error_fields(exc)
                    log_stage(
                        log, diagnostic_request_id, "provider_response_parsing", "end",
                        started_at=parsing_started, http_status=status,
                        error_category=category, error_code=code,
                    )
                if isinstance(exc, GeminiProviderError):
                    raise
                _raise_safe_provider_error(exc, client, provider,
                                           diagnostic_request_id=diagnostic_request_id)
            if diagnostic_request_id:
                log_stage(log, diagnostic_request_id, "provider_response_parsing", "end",
                          started_at=parsing_started, http_status=200)
            contents.append(model_content)

            for call in function_calls:
                name = str(getattr(call, "name", "") or "")
                args = getattr(call, "args", None)
                if not name or not isinstance(args, dict):
                    raise GeminiProviderError("Gemini returned invalid tool arguments.")
                validation_error = validate_registered_tool_call(registered_tools, name, args)
                fingerprint = (name, json.dumps(args, sort_keys=True, separators=(",", ":"), default=str))
                if total_tool_calls >= MAX_TOOL_CALLS:
                    result = {"error": "Tool-call limit reached. No additional tool was run."}
                    label = "tool-call limit"
                elif validation_error:
                    result = {"error": validation_error}
                    label = f"{name or 'unknown tool'} unavailable"
                    total_tool_calls += 1
                elif fingerprint in seen_calls:
                    result = {"error": "This identical tool request already ran. No duplicate query was performed."}
                    label = f"{name} duplicate prevented"
                    total_tool_calls += 1
                else:
                    total_tool_calls += 1
                    seen_calls.add(fingerprint)
                    try:
                        result, label = tool_executor(name, args)
                    except Exception:
                        result = {"error": "The authorized tool failed. No operational action was performed."}
                        label = f"{name} unavailable"
                    invoked.append(label)
                # Gemini accepts only the roles user and model; a function response is sent as user.
                contents.append(types.Content(
                    role="user",
                    parts=[_function_response_part(types, call, name, result)],
                ))

        raise GeminiProviderError("Gemini reached the tool-call limit before producing a final answer.")
    finally:
        try:
            client.close()
        except Exception:
            pass
