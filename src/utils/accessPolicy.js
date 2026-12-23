// UI helpers for shared/access-policy.json. The backend enforces the policy;
// these helpers only keep the interface from offering actions it would refuse.

export const H6_ASSIGNMENT_NOTICE = 'Nurse assignment changes are made only through the H6 Nurse Matching agent, which checks specialty, capacity and hospital and records Head Nurse approval.'

const RECORD_UPDATES = {
  patients: ['patients', patch => ({ discharge_status: patch.status })],
  shipments: ['logistics_shipments', patch => ({ shipment_status: patch.status })],
  devices: ['medical_devices', patch => ({ operational_status: patch.status })],
  nurses: ['nurses', patch => ({ employment_status: patch.status })],
  alerts: ['resilience_alerts', patch => ({ alert_status: patch.status })],
}

// Maps a UI collection update to its database PATCH. H6-controlled fields are
// removed even if a caller supplies them, and undefined values are dropped.
export function recordUpdatePayload(policy, collection, patch) {
  const entry = RECORD_UPDATES[collection]
  if (!entry) return null
  const [table, toBody] = entry
  const controlled = policy?.h6_controlled_fields?.[table] || []
  if (controlled.includes('*')) return null
  const body = Object.fromEntries(Object.entries(toBody(patch || {}))
    .filter(([field, value]) => value !== undefined && !controlled.includes(field)))
  return Object.keys(body).length ? { table, body } : null
}

// Mirrors the backend rule in h6_agent._recommendations: H6 refuses to match
// nurses for these patients, so the UI should not offer to open H6 for them.
const H6_INELIGIBLE_STATUSES = new Set(['discharged', 'closed', 'inactive'])
export const H6_INELIGIBLE_NOTICE = 'H6 does not match nurses for discharged, closed or inactive patients.'

export function isH6EligiblePatient(status) {
  return !H6_INELIGIBLE_STATUSES.has(String(status ?? '').trim().toLowerCase())
}

export function canExecuteScenario(policy, role, scenarioId) {
  return Boolean(role && policy?.scenario_execute?.[scenarioId]?.includes(role))
}
