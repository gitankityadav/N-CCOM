import { useEffect, useMemo, useState } from 'react'
import { Activity, Check, RefreshCw, ShieldAlert, X } from 'lucide-react'
import { h6EvidenceRows, parseH6Markdown } from '../utils/h6Markdown'
import { H6_REFRESH_WARNING, h6DecisionConfirmation } from '../utils/h6Decision'

async function readAgentResponse(response) {
  const contentType = response.headers.get('content-type') || ''
  if (!contentType.includes('application/json')) {
    await response.text()
    throw new Error(`H6 service returned a non-JSON response (HTTP ${response.status}).`)
  }
  try { return await response.json() }
  catch { throw new Error(`H6 service returned invalid JSON (HTTP ${response.status}).`) }
}

function responseError(payload, fallback) {
  const detail = payload?.detail
  return (typeof detail === 'string' ? detail : detail?.error || detail?.message) || payload?.error || fallback
}

function inlineContent(parts, keyPrefix) {
  return parts.map((part, index) => {
    const key = `${keyPrefix}-${index}`
    if (part.type === 'strong') return <strong key={key}>{part.value}</strong>
    if (part.type === 'emphasis') return <em key={key}>{part.value}</em>
    if (part.type === 'code') return <code key={key}>{part.value}</code>
    if (part.type === 'link') return <a key={key} href={part.href} target="_blank" rel="noreferrer">{part.value}</a>
    return <span key={key}>{part.value}</span>
  })
}

function H6Explanation({ content, evidence }) {
  const blocks = parseH6Markdown(content)
  const evidenceRows = h6EvidenceRows(evidence)
  const sections = []
  for (const block of blocks) {
    if (block.type === 'heading') sections.push({ heading: block, blocks: [] })
    else {
      if (!sections.length) sections.push({ heading: null, blocks: [] })
      sections[sections.length - 1].blocks.push(block)
    }
  }
  return <div className="h6-answer">
    {sections.map((section, sectionIndex) => {
      const headingText = section.heading?.parts.map(part => part.value).join(' ') || ''
      const kind = /candidate|recommendation|comparison/i.test(headingText) ? ' candidate' : ''
      return <section className={'h6-answer-section' + kind} key={`section-${sectionIndex}`}>
        {section.heading && <h4>{inlineContent(section.heading.parts, `heading-${sectionIndex}`)}</h4>}
        {section.blocks.map((block, blockIndex) => {
          const key = `block-${sectionIndex}-${blockIndex}`
          if (block.type === 'paragraph') return <p key={key}>{inlineContent(block.parts, key)}</p>
          if (block.type === 'list') {
            const List = block.ordered ? 'ol' : 'ul'
            return <List key={key}>{block.items.map((item, index) => <li key={`${key}-${index}`}>{inlineContent(item, `${key}-${index}`)}</li>)}</List>
          }
          if (block.type === 'quote') return <blockquote key={key}>{inlineContent(block.parts, key)}</blockquote>
          if (block.type === 'code-block') return <pre key={key}><code>{block.value}</code></pre>
          if (block.type === 'divider') return <hr key={key}/>
          if (block.type === 'table') return <div className="h6-answer-table-wrap" key={key}><table>
            <thead><tr>{block.headers.map((cell, index) => <th key={`${key}-h-${index}`}>{inlineContent(cell, `${key}-h-${index}`)}</th>)}</tr></thead>
            <tbody>{block.rows.map((row, rowIndex) => <tr key={`${key}-r-${rowIndex}`}>{block.headers.map((_, columnIndex) => <td key={`${key}-r-${rowIndex}-c-${columnIndex}`}>{inlineContent(row[columnIndex] || [], `${key}-r-${rowIndex}-c-${columnIndex}`)}</td>)}</tr>)}</tbody>
          </table></div>
          return null
        })}
      </section>
    })}
    {evidenceRows.length > 0 && <section className="h6-answer-section h6-deterministic-evidence">
      <h4>Deterministic H6 candidate evidence</h4>
      <div className="h6-answer-table-wrap"><table>
        <thead><tr><th>Rank</th><th>Candidate</th><th>Exact H6 score</th><th>Recorded reasons</th></tr></thead>
        <tbody>{evidenceRows.map(candidate => <tr key={`${candidate.rank}-${candidate.nurseName}`}>
          <td>{candidate.rank}</td><td>{candidate.nurseName}</td><td>{candidate.score}</td>
          <td>{candidate.reasons.length ? <ul>{candidate.reasons.map((reason, index) => <li key={`${candidate.rank}-reason-${index}`}>{reason}</li>)}</ul> : 'No reasons recorded'}</td>
        </tr>)}</tbody>
      </table></div>
    </section>}
  </div>
}

function measure(name, start, end, detail) {
  if (!globalThis.performance?.measure) return
  try { performance.measure(name, { start, end, detail }) } catch { /* Diagnostics must not affect the workflow. */ }
}

export default function H6NurseAgent({ apiBase, apiFetch, patients, nurses, onRefresh, initialPatientId = '' }) {
  const [patientId, setPatientId] = useState(initialPatientId)
  const [specialty, setSpecialty] = useState('')
  const [result, setResult] = useState(null)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [rejectReason, setRejectReason] = useState('')
  const [explanationMessages, setExplanationMessages] = useState([])
  const [explanationDraft, setExplanationDraft] = useState('')
  const [explanationBusy, setExplanationBusy] = useState(false)
  const [explanationError, setExplanationError] = useState('')
  const specialties = useMemo(() => [...new Set(nurses.map(n => n.specialty).filter(Boolean))].sort(), [nurses])
  const selectedPatient = patients.find(p => p.id === patientId)

  useEffect(() => {
    if (!specialty && specialties.length) setSpecialty(specialties[0])
  }, [specialties, specialty])

  // preserveStatus keeps a decision confirmation visible while the ranking refreshes.
  async function loadRecommendations({ preserveStatus = false } = {}) {
    if (!patientId || !specialty) return
    setBusy(true); setError('')
    if (!preserveStatus) setMessage('')
    try {
      const requestStarted = performance.now()
      const query = new URLSearchParams({ patient_id: patientId, specialty })
      const response = await apiFetch(`${apiBase}/api/h6/recommendations?${query}`)
      const payload = await readAgentResponse(response)
      if (!response.ok) throw new Error(responseError(payload, 'Could not generate H6 recommendations'))
      const responseReady = performance.now()
      measure('carecompass.h6.ranking.client', requestStarted, responseReady)
      setResult(payload)
      requestAnimationFrame(() => requestAnimationFrame(() =>
        measure('carecompass.h6.ranking.render', responseReady, performance.now())))
    } catch (e) { setError(e.message || 'Could not generate H6 recommendations') }
    finally { setBusy(false) }
  }

  useEffect(() => { setResult(null); setExplanationMessages([]); setExplanationError(''); if (patientId && specialty) loadRecommendations() }, [patientId, specialty])

  async function askH6(value = explanationDraft) {
    const content = value.trim()
    if (!content || !patientId || !specialty || explanationBusy) return
    const next = [...explanationMessages, { role: 'user', content }]
    setExplanationMessages(next); setExplanationDraft(''); setExplanationError(''); setExplanationBusy(true)
    const requestStarted = performance.now()
    try {
      const response = await apiFetch(`${apiBase}/api/h6/explain`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ patient_id: patientId, specialty, messages: next.slice(-16) }),
      })
      const payload = await readAgentResponse(response)
      if (!response.ok) throw new Error(responseError(payload, 'H6 explanation is unavailable'))
      if (typeof payload.answer !== 'string') throw new Error('H6 returned an invalid explanation.')
      const responseReady = performance.now()
      measure('carecompass.h6.explanation.client', requestStarted, responseReady,
        { serverTiming: response.headers.get('server-timing') || '' })
      setExplanationMessages([...next, {
        role: 'assistant', content: payload.answer, mode: payload.mode,
        evidence: payload.deterministic_evidence,
      }])
      requestAnimationFrame(() => requestAnimationFrame(() =>
        measure('carecompass.h6.explanation.render', responseReady, performance.now())))
    } catch (error) { setExplanationError(error.message || 'Gemini could not explain this ranking.') }
    finally { setExplanationBusy(false) }
  }

  async function decide(candidate, decision) {
    setBusy(true); setError(''); setMessage('')
    let confirmation
    try {
      const response = await apiFetch(`${apiBase}/api/h6/recommendations/${encodeURIComponent(patientId)}/${decision}`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(decision === 'approve'
          ? { nurse_id: candidate.nurse_id, specialty }
          : { nurse_id: candidate.nurse_id, specialty, reason: rejectReason }),
      })
      const payload = await readAgentResponse(response)
      if (!response.ok) throw new Error(responseError(payload, `Could not ${decision} recommendation`))
      confirmation = h6DecisionConfirmation(decision, candidate, selectedPatient?.name || patientId)
    } catch (e) {
      // A failed decision never shows a confirmation.
      setError(e.message || `Could not ${decision} recommendation`)
      setBusy(false)
      return
    }
    // The decision is saved. Refresh first, then show the confirmation so the refresh cannot clear it.
    if (decision === 'reject') setRejectReason('')
    let refreshWarning = ''
    try { await onRefresh() } catch { refreshWarning = H6_REFRESH_WARNING }
    await loadRecommendations({ preserveStatus: true })
    setMessage(confirmation + refreshWarning)
    setBusy(false)
  }

  return <section className="panel h6-agent-panel">
    <div className="panel-head"><div><h2><Activity/> H6 AI Nurse Assignment Agent</h2><p>Explainable nurse recommendations from live patient, nurse, and active assignment records. Priya Sharma’s approval is required for every assignment change.</p></div><span className="tag teal">HUMAN APPROVAL REQUIRED</span></div>
    <div className="h6-controls">
      <label>Patient<select value={patientId} onChange={e => setPatientId(e.target.value)}><option value="">Select a patient</option>{patients.filter(p => !/discharged|closed|inactive/i.test(p.status || '')).map(p => <option key={p.id} value={p.id}>{p.name} · {p.id} · {p.risk}</option>)}</select></label>
      <label>Care specialty<select value={specialty} onChange={e => setSpecialty(e.target.value)}>{specialties.map(value => <option key={value}>{value}</option>)}</select></label>
      <button className="secondary" disabled={!patientId || busy} onClick={loadRecommendations}><RefreshCw size={14}/> Refresh ranking</button>
    </div>
    {selectedPatient && <div className="h6-patient-context"><b>{selectedPatient.name}</b><span>{selectedPatient.id}</span><span>Care: {selectedPatient.care}</span><span>Condition: {selectedPatient.source?.primary_condition || selectedPatient.detail || 'Not recorded'}</span><span>Risk: {selectedPatient.risk}</span><span>Current nurse: {selectedPatient.nurse}</span></div>}
    {error && <p className="h6-error" role="alert">{error}</p>}{message && <p className="h6-success" role="status">{message}</p>}
    {busy && !result && <p className="empty">Calculating recommendations from live data…</p>}
    {result && <>
      {!result.ranked_candidates.length && <p className="empty">No eligible nurse matched the selected specialty, active availability, hospital and recorded capacity. Review excluded candidates below.</p>}
      <div className="h6-candidates">{result.ranked_candidates.map((candidate, index) => <article className="h6-candidate" key={candidate.nurse_id}>
        <div className="h6-rank">{index + 1}</div><div className="h6-candidate-main"><b>{candidate.nurse_name}</b><small>{candidate.nurse_id} · {candidate.specialty} · {candidate.shift || 'Shift not recorded'}</small><div className="h6-reasons">{candidate.reasons.map(reason => <span key={reason}>{reason}</span>)}</div>{candidate.patient_context_flags.map(flag => <small className="h6-flag" key={flag}><ShieldAlert size={13}/>{flag}</small>)}</div>
        <div className="h6-score"><b>{candidate.score.toFixed(1)}</b><small>H6 score</small><small>{candidate.current_load}/{candidate.capacity} assigned</small></div>
        <div className="h6-actions"><button className="h6-approve" disabled={busy || candidate.is_current_assignment} onClick={() => decide(candidate, 'approve')}><Check size={14}/>{candidate.is_current_assignment ? 'Currently assigned' : 'Priya: approve'}</button><button className="h6-reject" disabled={busy} onClick={() => decide(candidate, 'reject')}><X size={14}/>Reject</button></div>
      </article>)}</div>
      {result.excluded_candidates.length > 0 && <details className="h6-excluded"><summary>{result.excluded_candidates.length} excluded nurses</summary>{result.excluded_candidates.slice(0, 20).map(item => <span key={item.nurse_id}>{item.nurse_name} · {item.reason}</span>)}</details>}
      <div className="h6-limitations"><b>Decision support limitations</b><ul>{result.limitations.map(item => <li key={item}>{item}</li>)}</ul></div>
      <section className="h6-explainer" aria-label="Ask Sarah about the H6 ranking">
        <h3>Ask Sarah about this ranking</h3>
        <p>Gemini can explain or compare candidates using a freshly retrieved H6 ranking. It cannot change eligibility or approve an assignment.</p>
        {explanationMessages.map((item, index) => <article className={'h6-explainer-message '+item.role} key={index} data-h6-mode={item.role === 'assistant' ? item.mode : undefined}>
          <b className="h6-message-speaker">{item.role === 'user' ? 'You' : 'Sarah'}</b>
          {item.role === 'assistant'
            ? <><span className="h6-answer-provenance">Gemini explanation · deterministic H6 evidence</span><H6Explanation content={item.content} evidence={item.evidence}/></>
            : <p className="h6-user-message">{item.content}</p>}
        </article>)}
        {explanationBusy && <p className="h6-loading" role="status" aria-live="polite"><span className="h6-loading-dot"/>Refreshing the H6 evidence and preparing Sarah’s explanation…</p>}
        {explanationError && <p className="h6-error" role="alert">{explanationError}</p>}
        <form onSubmit={event => { event.preventDefault(); askH6() }}>
          <input value={explanationDraft} onChange={event => setExplanationDraft(event.target.value)} placeholder="Find a suitable nurse, compare candidates, or ask why…" aria-label="Ask Sarah about this H6 ranking" maxLength={1000}/>
          <button className="secondary" disabled={explanationBusy || !explanationDraft.trim()}>Ask Sarah</button>
        </form>
      </section>
    </>}
    {!patientId && <p className="empty">Choose a patient and care specialty to generate a read-only ranking.</p>}
    <input className="h6-reject-reason" value={rejectReason} onChange={e => setRejectReason(e.target.value)} maxLength={1000} placeholder="Optional reason for rejecting a recommendation" aria-label="Reason for rejecting a recommendation"/>
  </section>
}
