-- Drops platform tables only. work_orders NOT NULLs are not restored because live orders may lack values.
DROP TABLE IF EXISTS public.cc_revoked_sessions, public.cc_handover_notes, public.cc_visit_decisions,
  public.cc_device_placement, public.cc_ticket_evidence, public.cc_requisitions, public.cc_gap_policies,
  public.cc_notifications, public.cc_model_calls, public.cc_approvals, public.cc_agent_steps, public.cc_workflow_runs;
