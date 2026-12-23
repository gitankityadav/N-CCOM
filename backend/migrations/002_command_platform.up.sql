-- Unified command platform: agent runs, approvals, notifications and operational records.
-- Additive. The only change to an approved table is relaxing three NOT NULLs on work_orders so an
-- order can exist before it is dispatched, completed and given an outcome.
ALTER TABLE public.work_orders ALTER COLUMN dispatch_date_utc DROP NOT NULL;
ALTER TABLE public.work_orders ALTER COLUMN completion_date_utc DROP NOT NULL;
ALTER TABLE public.work_orders ALTER COLUMN outcome DROP NOT NULL;

CREATE TABLE IF NOT EXISTS public.cc_workflow_runs (
  run_id TEXT PRIMARY KEY,
  workflow TEXT NOT NULL,
  title TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('running','awaiting_approval','completed','failed','rejected')),
  subject_type TEXT NOT NULL,
  subject_id TEXT NOT NULL,
  hospital_id TEXT,
  patient_id TEXT,
  position INTEGER NOT NULL DEFAULT 0,
  input JSONB NOT NULL DEFAULT '{}'::jsonb,
  context JSONB NOT NULL DEFAULT '{}'::jsonb,
  result JSONB,
  error TEXT,
  synthetic_event BOOLEAN NOT NULL DEFAULT TRUE,
  started_by TEXT NOT NULL,
  started_role TEXT NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
-- One live run per workflow and subject: prevents duplicate operations.
CREATE UNIQUE INDEX IF NOT EXISTS ux_cc_runs_live ON public.cc_workflow_runs (workflow, subject_id)
  WHERE status IN ('running','awaiting_approval');
CREATE INDEX IF NOT EXISTS ix_cc_runs_created ON public.cc_workflow_runs (created_at DESC);

CREATE TABLE IF NOT EXISTS public.cc_agent_steps (
  step_id BIGSERIAL PRIMARY KEY,
  run_id TEXT REFERENCES public.cc_workflow_runs(run_id) ON DELETE CASCADE,
  seq INTEGER NOT NULL DEFAULT 0,
  agent_id TEXT NOT NULL,
  title TEXT NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('agent','human','action')),
  status TEXT NOT NULL CHECK (status IN ('running','awaiting_approval','completed','failed','degraded','rejected')),
  output JSONB,
  reasoning JSONB,
  error TEXT,
  requested_by TEXT,
  requested_role TEXT,
  hospital_id TEXT,
  patient_id TEXT,
  started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  finished_at TIMESTAMPTZ,
  duration_ms INTEGER
);
CREATE INDEX IF NOT EXISTS ix_cc_steps_run ON public.cc_agent_steps (run_id, seq);
CREATE INDEX IF NOT EXISTS ix_cc_steps_agent ON public.cc_agent_steps (agent_id, started_at DESC);

CREATE TABLE IF NOT EXISTS public.cc_approvals (
  approval_id TEXT PRIMARY KEY,
  run_id TEXT REFERENCES public.cc_workflow_runs(run_id) ON DELETE CASCADE,
  gate TEXT NOT NULL,
  title TEXT NOT NULL,
  hospital_id TEXT,
  patient_id TEXT,
  proposal JSONB NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','approved','rejected')),
  choice JSONB,
  note TEXT,
  decided_by TEXT,
  decided_role TEXT,
  requested_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  decided_at TIMESTAMPTZ,
  CONSTRAINT ck_cc_approval_person CHECK (status = 'pending' OR (decided_by IS NOT NULL AND decided_role IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS ix_cc_approvals_pending ON public.cc_approvals (gate) WHERE status = 'pending';

CREATE TABLE IF NOT EXISTS public.cc_model_calls (
  call_id BIGSERIAL PRIMARY KEY,
  agent_id TEXT NOT NULL,
  provider TEXT NOT NULL,
  model TEXT NOT NULL,
  status TEXT NOT NULL,
  error_code TEXT,
  latency_ms INTEGER NOT NULL,
  input_tokens INTEGER,
  output_tokens INTEGER,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.cc_notifications (
  notification_id BIGSERIAL PRIMARY KEY,
  role TEXT NOT NULL,
  hospital_id TEXT,
  nurse_id TEXT,
  severity TEXT NOT NULL,
  title TEXT NOT NULL,
  body TEXT NOT NULL,
  screen TEXT,
  run_id TEXT,
  dedupe_key TEXT UNIQUE,
  read_at TIMESTAMPTZ,
  read_by TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_cc_notifications_role ON public.cc_notifications (role, created_at DESC);

CREATE TABLE IF NOT EXISTS public.cc_gap_policies (
  gap_code TEXT PRIMARY KEY,
  level TEXT NOT NULL CHECK (level IN ('suggest','one_tap')),
  updated_by TEXT NOT NULL,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.cc_requisitions (
  requisition_id TEXT PRIMARY KEY,
  inventory_id TEXT NOT NULL REFERENCES public.inventory(inventory_id),
  distribution_center_id TEXT NOT NULL,
  item_name TEXT NOT NULL,
  quantity INTEGER NOT NULL CHECK (quantity BETWEEN 1 AND 100000),
  status TEXT NOT NULL CHECK (status IN ('need_approval','order_approval','ordered','received','declined')),
  quotes JSONB,
  chosen_supplier_id TEXT,
  unit_price NUMERIC(12,2),
  po_number TEXT,
  need_approved_by TEXT, need_approved_at TIMESTAMPTZ,
  order_approved_by TEXT, order_approved_at TIMESTAMPTZ,
  received_by TEXT, received_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_cc_req_open ON public.cc_requisitions (inventory_id)
  WHERE status IN ('need_approval','order_approval','ordered');

CREATE TABLE IF NOT EXISTS public.cc_ticket_evidence (
  ticket_id TEXT NOT NULL REFERENCES public.service_tickets(ticket_id),
  item TEXT NOT NULL CHECK (item IN ('fault_confirmed','work_performed','safety_test','device_cleaned')),
  note TEXT,
  recorded_by TEXT NOT NULL,
  recorded_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  PRIMARY KEY (ticket_id, item)
);

CREATE TABLE IF NOT EXISTS public.cc_device_placement (
  device_id TEXT PRIMARY KEY REFERENCES public.medical_devices(device_id),
  zone TEXT NOT NULL,
  updated_by TEXT NOT NULL,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.cc_visit_decisions (
  session_id TEXT PRIMARY KEY REFERENCES public.therapy_sessions(session_id),
  decision TEXT NOT NULL,
  weather JSONB,
  decided_by TEXT NOT NULL,
  decided_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.cc_handover_notes (
  note_id BIGSERIAL PRIMARY KEY,
  hospital_id TEXT NOT NULL,
  patient_id TEXT,
  body TEXT NOT NULL,
  author TEXT NOT NULL,
  acknowledged_by TEXT,
  acknowledged_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.cc_revoked_sessions (
  jti TEXT PRIMARY KEY,
  expires_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS ix_sessions_patient ON public.therapy_sessions (patient_id, scheduled_datetime_utc);
CREATE INDEX IF NOT EXISTS ix_sessions_status_time ON public.therapy_sessions (session_status, scheduled_datetime_utc);
CREATE INDEX IF NOT EXISTS ix_patients_hospital ON public.patients (hospital_id);
CREATE INDEX IF NOT EXISTS ix_patients_nurse ON public.patients (assigned_nurse_id);
CREATE INDEX IF NOT EXISTS ix_devices_hospital ON public.medical_devices (hospital_id, device_type);
CREATE INDEX IF NOT EXISTS ix_npa_nurse ON public.nurse_patient_assignment (nurse_id) WHERE active_status;
CREATE INDEX IF NOT EXISTS ix_npa_patient ON public.nurse_patient_assignment (patient_id) WHERE active_status;
CREATE INDEX IF NOT EXISTS ix_dpa_device ON public.device_patient_assignment (device_id) WHERE active_status;
CREATE INDEX IF NOT EXISTS ix_dpa_patient ON public.device_patient_assignment (patient_id) WHERE active_status;
CREATE INDEX IF NOT EXISTS ix_shipments_hospital ON public.logistics_shipments (destination_hospital_id, shipment_status);
CREATE INDEX IF NOT EXISTS ix_shipment_events_shipment ON public.shipment_events (shipment_id);
CREATE INDEX IF NOT EXISTS ix_audit_time ON public.audit_log (event_datetime_utc DESC);
CREATE INDEX IF NOT EXISTS ix_audit_entity ON public.audit_log (entity_id);
