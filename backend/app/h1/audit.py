from __future__ import annotations

import json
import secrets
import time
from typing import Any
from uuid import UUID

from app.permissions import actor_label


SCENARIO_ID = "H1_PATIENT_RISK_ASSESSMENT"


def write_audit(
    cursor: Any,
    actor: dict[str, Any],
    patient_id: str,
    action: str,
    values: dict[str, Any],
) -> None:
    cursor.execute(
        """
        INSERT INTO public.audit_log
          (audit_id,event_datetime_utc,entity_type,entity_id,action,previous_value,new_value,performed_by,scenario_id)
        VALUES (%s,NOW(),%s,%s,%s,%s,%s,%s,%s)
        """,
        (
            f"AUD-H1-{int(time.time() * 1000)}-{secrets.token_hex(4)}",
            "h1_assessment",
            patient_id,
            action,
            json.dumps(values, separators=(",", ":"), default=str),
            json.dumps(values, separators=(",", ":"), default=str),
            actor_label(actor),
            SCENARIO_ID,
        ),
    )


def assessment_audit_values(
    assessment_id: UUID,
    factor_count: int,
    mode: str,
    agent_status: str,
    provider_error_code: str | None,
) -> dict[str, Any]:
    return {
        "assessment_id": str(assessment_id),
        "factor_count": factor_count,
        "mode": mode,
        "agent_status": agent_status,
        "provider_error_code": provider_error_code,
    }
