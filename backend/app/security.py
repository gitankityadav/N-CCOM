"""HTTP hardening: security headers, request size limit and sign-in throttling."""
from __future__ import annotations

import logging
import re
import threading
import time

from fastapi import HTTPException
from starlette.responses import JSONResponse

HEADERS = {
    b"x-content-type-options": b"nosniff", b"x-frame-options": b"DENY", b"referrer-policy": b"no-referrer",
    b"permissions-policy": b"geolocation=(), microphone=(), camera=()", b"cross-origin-opener-policy": b"same-origin",
    b"content-security-policy": b"default-src 'none'; frame-ancestors 'none'", b"cache-control": b"no-store",
}


# Not stopped here. The /api/iot/ and /api/device/ routes check their own signed device tokens, and H6 explain writes a correlated
# diagnostic record before it refuses a caller without a session.
# /api/health/integrations answers only callers on this computer (checked in the route) and returns states, never data.
PUBLIC = ("/api/health", "/api/agent-health", "/api/health/integrations", "/api/auth/login", "/api/h6/explain")
PUBLIC_PREFIX = ("/api/iot/", "/api/device/")


class HardeningMiddleware:
    """Pure ASGI, so the size limit also covers chunked bodies that declare no length."""
    def __init__(self, app, max_body: int):
        self.app, self.max_body = app, max_body

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        docs = scope["path"] in ("/docs", "/redoc", "/openapi.json")
        headers = dict(scope["headers"])
        # First gate only: each route still verifies the token, the role and the record. This stops a new route
        # from being public by mistake, and hides input rules from callers without a session.
        if scope["path"].startswith("/api/") and scope["path"] not in PUBLIC and not scope["path"].startswith(PUBLIC_PREFIX) \
                and scope["method"] != "OPTIONS" and b"iot_token=" not in scope["query_string"] and not headers.get(b"authorization", b"").lower().startswith(b"bearer "):
            return await JSONResponse({"detail": "Authentication required."}, 401, {"WWW-Authenticate": "Bearer"})(scope, receive, self._sender(send, docs))
        length = headers.get(b"content-length", b"0")
        if not length.isdigit() or int(length) > self.max_body:
            return await JSONResponse({"detail": {"error": "The request is too large."}}, 413)(scope, receive, self._sender(send, docs))
        seen = 0

        async def limited():
            nonlocal seen
            message = await receive()
            seen += len(message.get("body", b""))
            if seen > self.max_body:
                raise HTTPException(413, {"error": "The request is too large."})
            return message
        await self.app(scope, limited, self._sender(send, docs))

    @staticmethod
    def _sender(send, docs):
        async def wrapped(message):
            if message["type"] == "http.response.start":
                have = {k.lower() for k, _ in message["headers"]}
                message["headers"] = list(message["headers"]) + [(k, v) for k, v in HEADERS.items() if k not in have and not (docs and k == b"content-security-policy")]
            await send(message)
        return wrapped


class RedactTokens(logging.Filter):
    """Bedside device pages carry a signed token in the address; keep it out of the access log."""
    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            record.args = tuple(re.sub(r"((?:iot_)?token=)[^&\s]+", r"\1[redacted]", a) if isinstance(a, str) else a for a in record.args)
        return True


logging.getLogger("uvicorn.access").addFilter(RedactTokens())


class LoginThrottle:
    """Five failures per login, or thirty per address, within five minutes. In-process, so per API instance."""
    WINDOW, PER_LOGIN, PER_ADDRESS = 300, 5, 30

    def __init__(self):
        self._fails: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def _recent(self, key: str, now: float) -> list[float]:
        kept = [t for t in self._fails.get(key, []) if now - t < self.WINDOW]
        if kept:
            self._fails[key] = kept
        else:
            self._fails.pop(key, None)
        return kept

    def check(self, login: str, address: str) -> None:
        now = time.time()
        with self._lock:
            by_login, by_address = self._recent("l:" + login, now), self._recent("a:" + address, now)
        blocked = by_login if len(by_login) >= self.PER_LOGIN else by_address if len(by_address) >= self.PER_ADDRESS else None
        if blocked:
            wait = max(1, round(self.WINDOW - (now - blocked[0])))
            raise HTTPException(429, "Too many sign-in attempts. Wait a few minutes and try again.", headers={"Retry-After": str(wait)})

    def failed(self, login: str, address: str) -> None:
        now = time.time()
        with self._lock:
            if len(self._fails) > 10000:
                for key in list(self._fails):
                    self._recent(key, now)
            for key in ("l:" + login[:254], "a:" + address):
                self._fails.setdefault(key, []).append(now)

    def succeeded(self, login: str) -> None:
        with self._lock:
            self._fails.pop("l:" + login, None)


throttle = LoginThrottle()
