"""Role permissions loaded from shared/access-policy.json and enforced server-side.

The same JSON file drives the React app's affordances, but only this module is
authoritative: every data read, mutation, workflow and scenario route checks it.
Roles that are not listed are denied.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from fastapi import HTTPException

POLICY_PATH = Path(__file__).resolve().parents[2] / "shared" / "access-policy.json"

H6_ASSIGNMENT_MESSAGE = (
    "Nurse assignment changes must be made through the H6 Nurse Matching agent, "
    "which validates eligibility and records Head Nurse approval."
)


class PolicyError(RuntimeError):
    """The access policy file is missing or would allow an H6 bypass."""


def _validate(policy: dict[str, Any]) -> dict[str, Any]:
    controlled = policy.get("h6_controlled_fields") or {}
    for role, tables in (policy.get("table_update") or {}).items():
        for table, fields in tables.items():
            blocked = controlled.get(table, [])
            if "*" in blocked or set(fields) & set(blocked):
                raise PolicyError(f"Access policy grants an H6-controlled field to {role} on {table}.")
    for role, tables in (policy.get("table_create") or {}).items():
        if any("*" in controlled.get(table, []) for table in tables):
            raise PolicyError(f"Access policy lets {role} create H6-controlled records.")
    return policy


@lru_cache
def load_policy(path: str | None = None) -> dict[str, Any]:
    try:
        policy = json.loads(Path(path or POLICY_PATH).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise PolicyError("The Care Compass access policy could not be loaded.") from exc
    return _validate(policy)


def actor_label(actor: dict[str, Any]) -> str:
    """Audit identity derived only from verified session claims."""
    name = str(actor.get("name") or "").strip()
    identifier = next((str(actor[key]).strip() for key in ("employeeId", "nurseId", "email")
                       if str(actor.get(key) or "").strip()), "")
    role = str(actor.get("role") or "").strip()
    if name and identifier:
        return f"{name} ({identifier})"
    return name or identifier or role or "Authenticated user"


def _role(actor: dict[str, Any]) -> str:
    return str(actor.get("role") or "")


def readable_tables(actor: dict[str, Any], all_tables: list[str]) -> list[str]:
    allowed = load_policy().get("table_read", {}).get(_role(actor), [])
    if "*" in allowed:
        return list(all_tables)
    return [table for table in all_tables if table in allowed]


def require_read(actor: dict[str, Any], table: str, all_tables: list[str]) -> None:
    if table not in readable_tables(actor, all_tables):
        raise HTTPException(status_code=403, detail={"error": "This account cannot access the requested operational dataset"})


def h6_controlled_fields_in(table: str, fields: list[str] | set[str]) -> list[str]:
    blocked = load_policy().get("h6_controlled_fields", {}).get(table, [])
    if "*" in blocked:
        return sorted(fields)
    return sorted(set(fields) & set(blocked))


def updatable_fields(actor: dict[str, Any], table: str) -> list[str]:
    return list(load_policy().get("table_update", {}).get(_role(actor), {}).get(table, []))


def can_update_table(actor: dict[str, Any], table: str) -> bool:
    return table in load_policy().get("table_update", {}).get(_role(actor), {})


def can_create(actor: dict[str, Any], table: str) -> bool:
    return table in load_policy().get("table_create", {}).get(_role(actor), [])


def has_capability(actor: dict[str, Any], capability: str) -> bool:
    return _role(actor) in load_policy().get("capabilities", {}).get(capability, [])


def require_capability(actor: dict[str, Any], capability: str, message: str) -> None:
    if not has_capability(actor, capability):
        raise HTTPException(status_code=403, detail={"error": message})


def can_execute_scenario(actor: dict[str, Any], scenario_id: str) -> bool:
    return _role(actor) in load_policy().get("scenario_execute", {}).get(scenario_id, [])
