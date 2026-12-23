# Sarah Copilot conversation storage

Sarah Copilot sends only the current user message to the API. The API owns the
conversation UUID and stores successful user/assistant exchanges in the isolated
`public.sarah_copilot_conversations` table. It derives ownership from the
verified signed session: Head Nurse employee ID, Nurse ID, or the signed login
identity for other permitted roles. The request cannot supply an owner or role.

Conversation retention is controlled by the root environment settings
`SARAH_COPILOT_IDLE_TTL_MINUTES`, `SARAH_COPILOT_ABSOLUTE_TTL_HOURS`,
`SARAH_COPILOT_MAX_MESSAGES`, and `SARAH_COPILOT_MAX_CONTEXT_CHARS`. The local
example values are two hours idle, 24 hours absolute, 40 messages, and 32,000
characters. Messages are limited to 4,000 characters from users and 8,000
characters from the assistant. Expired conversations are inaccessible
and up to 100 expired rows are opportunistically removed when a new conversation
is saved. For a continuously busy deployment, the operator should also schedule
the following bounded-table maintenance query during a quiet period:

```sql
DELETE FROM public.sarah_copilot_conversations WHERE expires_at <= NOW();
```

Omitting `conversation_id` starts a new conversation. Existing IDs must be
UUIDs issued by the backend and are always looked up with both the authenticated
owner and role; unknown, foreign-owner, role-mismatched, and expired IDs return
the same not-found response. Concurrent updates use a version check.

## Schema migration

The local managed startup applies the idempotent additive migration
`backend/migrations/001_sarah_copilot_conversations.up.sql`. It creates only the
conversation table and expiry index. The matching `.down.sql` removes only that
table and should be used only when its conversation data may be discarded.

Production operators should apply the `.up.sql` using Reshma's approved schema
migration process and the service database identity before deploying this
backend version. No production configuration is changed here. The runtime needs
ordinary `SELECT`, `INSERT`, `UPDATE`, and `DELETE` privileges on this table;
schema creation is a migration-time privilege, not a runtime requirement.

## Model context

Provider context uses explicit dataset/role field allowlists, with a 12-row cap.
H6 evidence has a separate ranking-only field projection; Sarah workspace data
is projected by section. Unknown fields are dropped. Only successful exchanges
are retained; intermediate provider tool-call payloads are not stored.
