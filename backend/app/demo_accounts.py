"""Local demo sign-in accounts, stored outside source control as Argon2id hashes.

The account file lives under the git-ignored .local/ folder by default and is
created or changed only with backend/scripts/demo_accounts.py. Plaintext
passwords are never stored. Demo accounts are a local development aid: they
are always off when NODE_ENV=production, and asking for them there is a
startup error rather than a silent fallback.
"""
from __future__ import annotations

import json
import logging
import os
import re
import secrets
import tempfile
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.config import REPO_ROOT
from app.permissions import load_policy

FILE_VERSION = 1
FILE_ENVIRONMENT = "local"
DEFAULT_ACCOUNTS_FILE = REPO_ROOT / ".local" / "auth" / "demo-accounts.json"
SCOPES = {"standard", "local_test"}
MODES = {"auto", "enabled", "disabled"}
MAX_PASSWORD_CHARS = 1024
LOGIN_PATTERN = re.compile(r"^[a-z0-9][a-z0-9._@+-]{2,253}$")
PROFILE_KEYS = {"name", "role", "employeeId", "nurseId", "hospitalId"}
# H6 approval is bound to this Head Nurse identity (h6_agent._require_head_nurse).
HEAD_NURSE_EMPLOYEE_ID = "NUR0001"
NURSE_ID_PATTERN = re.compile(r"^NUR\d{5}$")
HOSPITAL_ID_PATTERN = re.compile(r"^HOSP\d{4}$")
# Personas whose API access is limited to one hospital must say which one.
HOSPITAL_SCOPED_ROLES = {"Patient Care Coordinator", "Biomedical Engineer Manager"}

log = logging.getLogger("care_compass.auth")
hasher = PasswordHasher()  # argon2id with the library's RFC 9106 default parameters


class DemoAccountError(RuntimeError):
    """The demo-account configuration is unsafe or invalid. Messages never contain secrets."""


@dataclass(frozen=True)
class DemoAccount:
    logins: tuple[str, ...]
    password_hash: str
    profile: dict[str, str]
    scope: str
    disabled: bool = False


def normalize_login(value: Any) -> str:
    return str(value or "").strip().lower()


def known_roles() -> set[str]:
    return set(load_policy()["table_read"])


def validate_profile(profile: Any, where: str) -> dict[str, str]:
    if not isinstance(profile, dict):
        raise DemoAccountError(f"{where}: profile must be an object")
    extra = set(profile) - PROFILE_KEYS
    if extra:
        raise DemoAccountError(f"{where}: unsupported profile field(s): {', '.join(sorted(extra))}")
    name, role = profile.get("name"), profile.get("role")
    if not isinstance(name, str) or not name.strip() or len(name) > 120:
        raise DemoAccountError(f"{where}: name is required (at most 120 characters)")
    if role not in known_roles():
        raise DemoAccountError(f"{where}: role is not defined in shared/access-policy.json")
    nurse_id, employee_id = profile.get("nurseId"), profile.get("employeeId")
    if role == "Nurse" and not (isinstance(nurse_id, str) and NURSE_ID_PATTERN.match(nurse_id)):
        raise DemoAccountError(f"{where}: a Nurse account needs nurseId like NUR00017")
    if role != "Nurse" and nurse_id is not None:
        raise DemoAccountError(f"{where}: only Nurse accounts may carry a nurseId")
    if role == "Head Nurse" and employee_id != HEAD_NURSE_EMPLOYEE_ID:
        raise DemoAccountError(f"{where}: the Head Nurse account must use employeeId {HEAD_NURSE_EMPLOYEE_ID}")
    if role != "Head Nurse" and employee_id is not None:
        raise DemoAccountError(f"{where}: only the Head Nurse account may carry an employeeId")
    hospital_id = profile.get("hospitalId")
    if hospital_id is not None and not (isinstance(hospital_id, str) and HOSPITAL_ID_PATTERN.match(hospital_id)):
        raise DemoAccountError(f"{where}: hospitalId must look like HOSP0034")
    if role in HOSPITAL_SCOPED_ROLES and hospital_id is None:
        raise DemoAccountError(f"{where}: a {role} account needs a hospitalId")
    return {key: value.strip() if isinstance(value, str) else value for key, value in profile.items()}


def validate_password_hash(value: Any, where: str) -> str:
    if not isinstance(value, str) or not value.startswith("$argon2id$"):
        raise DemoAccountError(f"{where}: password_hash must be an Argon2id hash")
    try:
        from argon2 import extract_parameters
        extract_parameters(value)
    except Exception:
        raise DemoAccountError(f"{where}: password_hash is malformed") from None
    return value


def parse_document(document: Any) -> list[DemoAccount]:
    """Validate a decoded account file. Raises DemoAccountError on any problem."""
    if not isinstance(document, dict):
        raise DemoAccountError("account file must contain a JSON object")
    if document.get("version") != FILE_VERSION:
        raise DemoAccountError(f"account file version must be {FILE_VERSION}")
    if document.get("environment") != FILE_ENVIRONMENT:
        raise DemoAccountError(f"account file environment must be '{FILE_ENVIRONMENT}'; demo accounts are local-only")
    entries = document.get("accounts")
    if not isinstance(entries, list):
        raise DemoAccountError("account file must contain an 'accounts' list")
    seen: set[str] = set()
    accounts = []
    for index, entry in enumerate(entries):
        where = f"account #{index + 1}"
        if not isinstance(entry, dict):
            raise DemoAccountError(f"{where}: must be an object")
        if "password" in entry or "password" in (entry.get("profile") or {}):
            raise DemoAccountError(f"{where}: plaintext passwords are not allowed; store password_hash only")
        extra = set(entry) - {"logins", "password_hash", "profile", "scope", "disabled"}
        if extra:
            raise DemoAccountError(f"{where}: unsupported field(s): {', '.join(sorted(extra))}")
        logins = entry.get("logins")
        if not isinstance(logins, list) or not logins:
            raise DemoAccountError(f"{where}: at least one login is required")
        normalized = tuple(normalize_login(login) for login in logins)
        for login in normalized:
            if not LOGIN_PATTERN.match(login):
                raise DemoAccountError(f"{where}: login '{login}' has unsupported characters")
            if login in seen:
                raise DemoAccountError(f"{where}: login '{login}' is defined more than once")
            seen.add(login)
        scope = entry.get("scope", "standard")
        if scope not in SCOPES:
            raise DemoAccountError(f"{where}: scope must be one of {', '.join(sorted(SCOPES))}")
        disabled = entry.get("disabled", False)
        if not isinstance(disabled, bool):
            raise DemoAccountError(f"{where}: disabled must be true or false")
        accounts.append(DemoAccount(
            disabled=disabled,
            logins=normalized,
            password_hash=validate_password_hash(entry.get("password_hash"), where),
            profile=validate_profile(entry.get("profile"), where),
            scope=scope,
        ))
    return accounts


def serialize(accounts: list[DemoAccount]) -> dict[str, Any]:
    return {
        "version": FILE_VERSION,
        "environment": FILE_ENVIRONMENT,
        "_comment": "Generated by backend/scripts/demo_accounts.py. Argon2id hashes only. Never commit this file.",
        "accounts": [
            {"logins": list(a.logins), "password_hash": a.password_hash, "profile": a.profile, "scope": a.scope, **({"disabled": True} if a.disabled else {})}
            for a in accounts
        ],
    }


def read_file(path: Path) -> list[DemoAccount]:
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        raise DemoAccountError(f"{path.name} is not valid JSON") from None
    return parse_document(document)


def accounts_file(settings) -> Path:
    configured = settings.carecompass_demo_accounts_file.strip()
    return Path(configured).expanduser() if configured else DEFAULT_ACCOUNTS_FILE


def demo_accounts_enabled(settings) -> bool:
    """Decide whether local demo sign-in is on. Refuses unsafe production settings loudly."""
    mode = settings.carecompass_demo_accounts.strip().lower() or "auto"
    if mode not in MODES:
        raise DemoAccountError("CARECOMPASS_DEMO_ACCOUNTS must be auto, enabled or disabled")
    production = settings.node_env.strip().lower() == "production"
    if production:
        if mode == "enabled" or settings.carecompass_demo_accounts_file.strip():
            raise DemoAccountError(
                "Demo accounts cannot be enabled when NODE_ENV=production. "
                "Unset CARECOMPASS_DEMO_ACCOUNTS/CARECOMPASS_DEMO_ACCOUNTS_FILE or set CARECOMPASS_DEMO_ACCOUNTS=disabled.")
        return False
    if mode == "disabled":
        return False
    if mode == "enabled":
        return True
    # auto: only alongside the isolated local database.
    return settings.carecompass_local_database_only and settings.is_configured_local_database


class DemoAccountStore:
    """Loads the account file once per change and verifies passwords in constant work."""

    def __init__(self, settings):
        self.settings = settings
        self.enabled = demo_accounts_enabled(settings)
        self.path = accounts_file(settings)
        self._cache_key: tuple[float, int] | None = None
        self._by_login: dict[str, DemoAccount] = {}
        # Unknown logins are verified against this hash so they take as long as known ones.
        self._dummy_hash = hasher.hash(secrets.token_urlsafe(32))

    def include_local_test_accounts(self) -> bool:
        return self.settings.node_env.strip().lower() != "production" and self.settings.is_configured_local_database

    def check_configuration(self) -> str:
        """Validate at startup. Returns a short status; raises DemoAccountError if the file is unsafe."""
        if not self.enabled:
            return "disabled"
        if not self.path.exists():
            log.warning("Demo sign-in is enabled but no account file exists. Run backend/scripts/demo_accounts.py.")
            return "not configured"
        self._load()
        return f"{len(set(id(a) for a in self._by_login.values()))} account(s)"

    def _load(self) -> dict[str, DemoAccount]:
        stat = self.path.stat()
        key = (stat.st_mtime, stat.st_size)
        if key != self._cache_key:
            accounts = read_file(self.path)
            if not self.include_local_test_accounts():
                accounts = [a for a in accounts if a.scope != "local_test"]
            self._by_login = {login: account for account in accounts for login in account.logins}
            self._cache_key = key
        return self._by_login

    def available(self) -> bool:
        return self.enabled and self.path.exists()

    def authenticate(self, login: Any, password: Any) -> dict[str, str] | None:
        """Return the account profile for valid credentials, otherwise None."""
        login_id = normalize_login(login)
        password = password if isinstance(password, str) else ""
        account = self._load().get(login_id) if self.available() else None
        candidate_hash = account.password_hash if account else self._dummy_hash
        try:
            ok = hasher.verify(candidate_hash, password[:MAX_PASSWORD_CHARS])
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            ok = False
        if not ok or account is None or account.disabled or len(password) > MAX_PASSWORD_CHARS:
            return None
        return dict(account.profile)

    def is_disabled(self, login: Any) -> bool:
        account = self._load().get(normalize_login(login)) if self.available() else None
        return account is None or account.disabled

    def accounts(self) -> list[DemoAccount]:
        return list({id(a): a for a in self._load().values()}.values()) if self.available() else []

    def replace(self, login: str, **changes: Any) -> DemoAccount:
        """Update one account atomically. Callers are responsible for authorisation and audit."""
        login_id = normalize_login(login)
        accounts = read_file(self.path)
        index = next((i for i, a in enumerate(accounts) if login_id in a.logins), None)
        if index is None:
            raise DemoAccountError("Account not found")
        accounts[index] = replace(accounts[index], **changes)
        document = serialize(accounts)
        parse_document(document)
        fd, tmp = tempfile.mkstemp(prefix=".demo-accounts-", dir=self.path.parent)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(document, handle, indent=2)
        os.replace(tmp, self.path)
        self._cache_key = None
        return accounts[index]
