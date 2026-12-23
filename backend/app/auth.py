"""Signed session tokens, and sign-in against the hashed local demo accounts.

Account definitions and password hashes live outside source control; see
app/demo_accounts.py and backend/scripts/demo_accounts.py.
"""
import base64
import hashlib
import hmac
import json
import secrets
import time

from fastapi import HTTPException, Request
from app.config import get_settings
from app.demo_accounts import DemoAccountStore

_secret = get_settings().carecompass_session_secret.encode()
_store: DemoAccountStore | None = None


# Revoked session ids -> expiry. Loaded from cc_revoked_sessions at startup and written through on logout.
_revoked: dict[str, float] = {}


def revoke_session(jti: str, expires_at: float) -> None:
    now = time.time()
    for key in [k for k, exp in _revoked.items() if exp < now]:
        _revoked.pop(key, None)
    _revoked[jti] = expires_at


def _account_disabled(login: str) -> bool:
    store = account_store()
    return any(login in a.logins and a.disabled for a in store.accounts())


def account_store() -> DemoAccountStore:
    global _store
    if _store is None:
        _store = DemoAccountStore(get_settings())
    return _store


def authenticate(login, password) -> dict | None:
    """Profile for valid demo credentials, otherwise None. Never says which part was wrong."""
    return account_store().authenticate(login, password)


def _b64(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode().rstrip("=")


def issue_token(user: dict) -> str:
    lifetime = max(1, get_settings().carecompass_session_hours) * 3600
    payload = _b64(json.dumps({**user, "exp": int(time.time()) + lifetime, "jti": secrets.token_hex(16), "purpose": "session"}, separators=(",", ":")).encode())
    signature = _b64(hmac.new(_secret, payload.encode(), hashlib.sha256).digest())
    return payload + "." + signature


def get_actor(request: Request) -> dict:
    authorization = request.headers.get("authorization", "")
    if not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Sign in required")
    try:
        payload, signature = authorization[7:].split(".", 1)
        expected = _b64(hmac.new(_secret, payload.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(signature, expected):
            raise ValueError("signature")
        user = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        if user.get("exp", 0) < time.time():
            raise ValueError("expired")
        if user.get("purpose") != "session":
            raise ValueError("purpose")
        if user.get("jti") and user["jti"] in _revoked:
            raise ValueError("revoked")
        if user.get("jti") and user.get("email") and account_store().enabled and _account_disabled(user["email"]):
            raise ValueError("disabled")
        if user.get("role") == "Head Nurse" and user.get("employeeId") in {"0001", "NUR0001"}:
            # Keep existing signed sessions valid while exposing the canonical app identity.
            user["name"] = "Emily Carter"
            user["employeeId"] = "NUR0001"
        return user
    except Exception:
        raise HTTPException(status_code=401, detail="Session expired or invalid")


def issue_iot_token(patient_id: str) -> str:
    payload = _b64(json.dumps({"patient_id": patient_id, "exp": int(time.time()) + 30 * 86400, "purpose": "iot_patient"}, separators=(",", ":")).encode())
    signature = _b64(hmac.new(_secret, payload.encode(), hashlib.sha256).digest())
    return payload + "." + signature


def patient_simulator_enabled() -> bool:
    settings = get_settings()
    if settings.node_env.lower() == "production":
        return False
    if not settings.carecompass_enable_patient_simulator:
        return False
    return settings.is_configured_local_database


def issue_simulator_iot_token(patient_id: str) -> str:
    payload = _b64(json.dumps({
        "patient_id": patient_id,
        "exp": int(time.time()) + 15 * 60,
        "purpose": "iot_patient_simulator",
    }, separators=(",", ":")).encode())
    signature = _b64(hmac.new(_secret, payload.encode(), hashlib.sha256).digest())
    return payload + "." + signature


def get_iot_patient(token: str, *, allow_simulator: bool = False) -> str:
    try:
        payload, signature = token.split(".", 1)
        expected = _b64(hmac.new(_secret, payload.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(signature, expected):
            raise ValueError("signature")
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        purpose = claims.get("purpose")
        valid_purpose = purpose == "iot_patient" or (allow_simulator and purpose == "iot_patient_simulator")
        if claims.get("exp", 0) < time.time() or not valid_purpose:
            raise ValueError("expired or invalid purpose")
        return str(claims["patient_id"])
    except Exception:
        raise HTTPException(status_code=401, detail="Patient QR link is invalid or expired")
