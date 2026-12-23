// Wording for H6 decision outcomes. Only called after the server confirmed the decision.

export function h6DecisionConfirmation(decision, candidate, patientName) {
  const nurse = `${candidate?.nurse_name || 'The selected nurse'}${candidate?.nurse_id ? ` (${candidate.nurse_id})` : ''}`
  const patient = patientName || 'this patient'
  if (decision === 'approve') return `Assignment approved and saved: ${nurse} is now the assigned nurse for ${patient}.`
  if (decision === 'reject') return `Recommendation rejected: ${nurse} was not assigned to ${patient}. The decision is recorded in the audit trail.`
  throw new Error(`Unknown H6 decision: ${decision}`)
}

export const H6_REFRESH_WARNING = ' The dashboard could not be refreshed; reload the page to see the latest records.'
