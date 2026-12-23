-- Separate, short-lived Sarah Copilot context. No clinical tables are altered.
CREATE TABLE IF NOT EXISTS public.sarah_copilot_conversations (
    conversation_id UUID PRIMARY KEY,
    owner_id TEXT NOT NULL,
    owner_role TEXT NOT NULL,
    messages JSONB NOT NULL DEFAULT '[]'::jsonb,
    version INTEGER NOT NULL DEFAULT 0 CHECK (version >= 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at TIMESTAMPTZ NOT NULL,
    CONSTRAINT sarah_copilot_messages_array CHECK (jsonb_typeof(messages) = 'array')
);

CREATE INDEX IF NOT EXISTS ix_sarah_copilot_conversations_expiry
    ON public.sarah_copilot_conversations (expires_at);
