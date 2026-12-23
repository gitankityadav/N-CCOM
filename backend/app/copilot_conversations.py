"""Owner-scoped, short-lived Sarah Copilot conversation storage."""
from __future__ import annotations

from datetime import datetime
import json
from typing import Any
from uuid import UUID, uuid4

from fastapi import HTTPException

from app.config import get_settings
from app.database import get_db_pool


MAX_USER_MESSAGE_CHARS = 4_000
MAX_ASSISTANT_MESSAGE_CHARS = 8_000
EXPIRED_CLEANUP_BATCH = 100


def authenticated_owner(actor: dict[str, Any]) -> tuple[str, str]:
    """Return a stable principal from the verified signed session claims."""
    role = str(actor.get("role") or "").strip()
    if role == "Head Nurse":
        principal = actor.get("employeeId")
    elif role == "Nurse":
        principal = actor.get("nurseId")
    else:
        # This claim is set by the backend login route and covered by the session HMAC.
        principal = actor.get("email")
    if not role or not isinstance(principal, str) or not principal.strip():
        raise HTTPException(status_code=401, detail={"error": "Authenticated account identity is unavailable."})
    return f"{role.casefold()}:{principal.strip().casefold()}", role


def _conversation_not_found() -> HTTPException:
    # Identical response for unknown IDs, other owners, role changes and expiry.
    return HTTPException(status_code=404, detail={"error": "Conversation is unavailable or expired. Start a new conversation."})


def _bound_history(messages: list[dict[str, str]], max_messages: int, max_chars: int) -> list[dict[str, str]]:
    """Retain only complete recent exchanges within fixed message and text limits."""
    pairs: list[tuple[dict[str, str], dict[str, str]]] = []
    for index in range(0, len(messages) - 1, 2):
        user, assistant = messages[index:index + 2]
        if user.get("role") == "user" and assistant.get("role") == "assistant":
            pairs.append((user, assistant))
    kept: list[tuple[dict[str, str], dict[str, str]]] = []
    chars = 0
    for user, assistant in reversed(pairs[-(max_messages // 2):]):
        exchange_chars = len(user["content"]) + len(assistant["content"])
        if chars + exchange_chars > max_chars:
            break
        kept.append((user, assistant))
        chars += exchange_chars
    return [message for pair in reversed(kept) for message in pair]


def load_conversation(conversation_id: UUID, actor: dict[str, Any]) -> tuple[list[dict[str, str]], int]:
    owner_id, owner_role = authenticated_owner(actor)
    settings = get_settings()
    with get_db_pool().connection() as conn, conn.cursor() as cur:
        cur.execute("""
            SELECT owner_role,messages,version
            FROM public.sarah_copilot_conversations
            WHERE conversation_id=%s AND owner_id=%s AND expires_at>NOW()
        """, (conversation_id, owner_id))
        row = cur.fetchone()
    if not row or row[0] != owner_role:
        raise _conversation_not_found()
    messages = row[1] if isinstance(row[1], list) else json.loads(row[1])
    return _bound_history(messages, settings.sarah_copilot_max_messages,
                          settings.sarah_copilot_max_context_chars), int(row[2])


def save_exchange(
    *,
    conversation_id: UUID,
    actor: dict[str, Any],
    previous_messages: list[dict[str, str]],
    expected_version: int | None,
    user_message: str,
    assistant_message: str,
) -> datetime:
    owner_id, owner_role = authenticated_owner(actor)
    settings = get_settings()
    user_message = user_message.strip()
    assistant_message = assistant_message.strip()
    if not user_message or len(user_message) > MAX_USER_MESSAGE_CHARS:
        raise HTTPException(status_code=422, detail={"error": "Message is empty or too long."})
    if not assistant_message or len(assistant_message) > MAX_ASSISTANT_MESSAGE_CHARS:
        raise HTTPException(status_code=502, detail={"error": "Copilot returned an invalid answer."})
    messages = _bound_history([
        *previous_messages,
        {"role": "user", "content": user_message},
        {"role": "assistant", "content": assistant_message},
    ], settings.sarah_copilot_max_messages, settings.sarah_copilot_max_context_chars)
    encoded = json.dumps(messages, ensure_ascii=False)
    pool = get_db_pool()
    with pool.connection() as conn, conn.transaction(), conn.cursor() as cur:
        if expected_version is None:
            # Opportunistic bounded cleanup: expired records are never returned.
            cur.execute("""
                WITH expired AS (
                    SELECT conversation_id FROM public.sarah_copilot_conversations
                    WHERE expires_at<=NOW() ORDER BY expires_at LIMIT %s
                )
                DELETE FROM public.sarah_copilot_conversations c
                USING expired e WHERE c.conversation_id=e.conversation_id
            """, (EXPIRED_CLEANUP_BATCH,))
            cur.execute("""
                INSERT INTO public.sarah_copilot_conversations
                    (conversation_id,owner_id,owner_role,messages,version,expires_at)
                VALUES (%s,%s,%s,%s::jsonb,1,
                    LEAST(NOW()+(%s * INTERVAL '1 minute'),NOW()+(%s * INTERVAL '1 hour')))
                RETURNING expires_at
            """, (conversation_id, owner_id, owner_role, encoded,
                  settings.sarah_copilot_idle_ttl_minutes, settings.sarah_copilot_absolute_ttl_hours))
            row = cur.fetchone()
        else:
            cur.execute("""
                UPDATE public.sarah_copilot_conversations
                SET messages=%s::jsonb, version=version+1, updated_at=NOW(),
                    expires_at=LEAST(NOW()+(%s * INTERVAL '1 minute'),created_at+(%s * INTERVAL '1 hour'))
                WHERE conversation_id=%s AND owner_id=%s AND owner_role=%s
                  AND version=%s AND expires_at>NOW()
                RETURNING expires_at
            """, (encoded, settings.sarah_copilot_idle_ttl_minutes, settings.sarah_copilot_absolute_ttl_hours,
                  conversation_id, owner_id, owner_role, expected_version))
            row = cur.fetchone()
    if not row:
        raise _conversation_not_found()
    return row[0]


def new_conversation_id() -> UUID:
    return uuid4()
