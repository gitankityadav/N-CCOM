-- Token and cost accounting for command-platform reasoning. Additive only: existing rows keep NULL in new columns.
-- status now also records 'cache_hit' (answered from the cache, no tokens) and 'skipped' (budget or circuit breaker).
ALTER TABLE public.cc_model_calls
  ADD COLUMN IF NOT EXISTS thinking_tokens INTEGER,
  ADD COLUMN IF NOT EXISTS tier TEXT,
  ADD COLUMN IF NOT EXISTS estimated_cost_usd NUMERIC(14, 6);
CREATE INDEX IF NOT EXISTS ix_cc_model_calls_created ON public.cc_model_calls (created_at);
