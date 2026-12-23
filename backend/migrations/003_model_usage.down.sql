DROP INDEX IF EXISTS public.ix_cc_model_calls_created;
ALTER TABLE public.cc_model_calls
  DROP COLUMN IF EXISTS estimated_cost_usd,
  DROP COLUMN IF EXISTS tier,
  DROP COLUMN IF EXISTS thinking_tokens;
