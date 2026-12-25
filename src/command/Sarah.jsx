import React, { useEffect, useRef, useState } from 'react'
import { ArrowRight, BrainCircuit, CheckCircle2, CircleAlert, CircleDashed, ExternalLink, Loader2, Lock, Send, ShieldCheck, XCircle } from 'lucide-react'
import { post, stream } from './api'
import { Badge, Btn, Notice, useApp } from './ui'

// Sarah coordinates the care agents H1-H6 (POST /api/command/sarah/plan, then /run/stream). She has no logic of her own:
// the server runs the real agents and reports each one as it is engaged, records each run, builds the patient's current
// status from the records and offers the existing approval workflows.
export const CARE_AGENTS = [['H1', 'Patient Risk Assessment'], ['H2', 'Care Adherence Monitor'], ['H3', 'Home Device Issue Monitor'], ['H4', 'Care Eligibility Checker'], ['H5', 'Care Action Coordinator'], ['H6', 'Nurse Matching and Scheduling']]
const NAME = Object.fromEntries(CARE_AGENTS)
const ORDER = ['H2', 'H3', 'H1', 'H4', 'H6', 'H5']
export const canUseSarah = me => CARE_AGENTS.some(([id]) => me.agents.includes(id))
// The Head Nurse oversees every nurse and the patients under them, so her suggestions start from the nurses.
const OVERSEE = ['Which nurses\' patients missed the most sessions?', 'Review the nurses\' caseloads: missed sessions and home devices']
const TRY = ['Current status of the patient with the most missed sessions', 'Which home devices need attention?', 'Find a nurse for the patient with the most missed sessions']
const STATE = {
  queued: ['Queued', CircleDashed, 'grey'], running: ['Checking records', Loader2, 'blue'], checked: ['Records checked', CheckCircle2, 'blue'], reasoning: ['Gemini reasoning', BrainCircuit, 'blue'],
  completed: ['Done', CheckCircle2, 'teal'], degraded: ['Done, rules only', CheckCircle2, 'teal'],
  needs_information: ['Needs information', CircleAlert, 'amber'], refused: ['Refused', XCircle, 'red'], not_permitted: ['Not for your role', Lock, 'grey'], failed: ['Failed', XCircle, 'red'],
}
const FINAL = new Set(['completed', 'degraded', 'needs_information', 'refused', 'not_permitted', 'failed'])
const BUSY = new Set(['running', 'reasoning'])

function Reasoning({ r, kind }) {
  if (!r) return <p className="mute">{kind === 'rule-based' ? 'Rule-based agent: it does not use Gemini.' : 'No evidence to reason over, so Gemini was not asked.'}</p>
  if (r.status !== 'available') return <p><Badge tone="grey">Rules only</Badge> {r.message}</p>
  return <div className="reason"><p><Badge tone="blue">Gemini · {r.model}</Badge>{r.cached ? ' (reused)' : ''}</p><p>{r.summary}</p>{r.suggested_next_step && <p><b>Suggested next step:</b> {r.suggested_next_step}</p>}</div>
}

function Step({ s }) {
  const [label, Icon, tone] = STATE[s.status] || STATE.failed
  const done = s.status === 'completed' || s.status === 'degraded'
  return <li className={`sstep t-${tone} ${BUSY.has(s.status) ? 'busy' : ''}`}><details open={false}>
    <summary><Icon size={16} className={BUSY.has(s.status) ? 'spin' : ''} aria-hidden="true" /><b>{s.id}</b><span className="sname">{s.name}</span><Badge tone={tone}>{label}</Badge></summary>
    {s.summary && <p className="ssum">{s.summary}</p>}{s.message && <p className="ssum">{s.message}</p>}
    {done && s.step_id && <div className="sdetail">
      {s.findings?.length > 0 && <><h4>Findings</h4><ul>{s.findings.map((f, i) => <li key={i}>{f}</li>)}</ul></>}
      {s.recommendations?.length > 0 && <><h4>Recommends</h4><ul>{s.recommendations.map((f, i) => <li key={i}>{f}</li>)}</ul></>}
      {s.evidence?.length > 0 && <><h4>Evidence</h4><ul className="ev">{s.evidence.map(e => <li key={e.ref}><code>{e.ref}</code> {e.label}: <b>{String(e.value)}</b> <small>{e.source}</small></li>)}</ul></>}
      {s.missing?.length > 0 && <><h4>Missing information</h4><ul>{s.missing.map((f, i) => <li key={i}>{f}</li>)}</ul></>}
      <h4>Reasoning</h4><Reasoning r={s.reasoning} kind={s.kind} />
      <small>Step {s.step_id} · {s.duration_ms} ms · recorded in the audit trail</small>
    </div>}
  </details></li>
}

/** Where the patient is now, with links into the app to follow the progress. */
function StatusCard({ s, onDone }) {
  const { me, go } = useApp()
  const links = s.links.map(l => ({ ...l, screen: l.screens.find(x => me.screens.includes(x)) })).filter(l => l.screen)
  return <section className={`pstatus t-${s.tone}`} aria-label={`Current status of ${s.patient_id}`}>
    <header><small>Current status</small><h3>{s.name}{s.name !== s.patient_id && <span> · {s.patient_id}</span>}</h3></header>
    <ol className="stages" aria-label="Care journey">{s.stages.map((x, i) => <li key={x} className={i + 1 < s.at ? 'past' : i + 1 === s.at ? 'now' : ''} aria-current={i + 1 === s.at ? 'step' : undefined}><i>{i + 1}</i><span>{x}</span></li>)}</ol>
    <p className="stage"><Badge tone={s.tone}>{s.label}</Badge> {s.detail}</p>
    {s.next_action && <p className="next"><b>Next action (H5):</b> {s.next_action}</p>}
    <dl className="facts">{s.facts.map(f => <div key={f.label + f.value}><dt>{f.label}</dt><dd>{String(f.value)}</dd></div>)}</dl>
    {links.length > 0 && <div className="row wrap links">{links.map((l, i) => <Btn key={l.label} small kind={i ? '' : 'primary'} icon={ExternalLink} onClick={() => { onDone?.(); go(l.screen, l.params) }}>{l.label}</Btn>)}</div>}
    <small className="mute">{s.basis}</small>
  </section>
}

function Reply({ m, onDone }) {
  const { me, go, startWorkflow } = useApp()
  if (m.error && !m.plan) return <Notice tone="red">{m.error}</Notice>
  const { plan, result } = m
  const live = m.live || {}
  const steps = result?.steps || ORDER.filter(id => id in live).map(id => ({ id, name: NAME[id], status: live[id], summary: m.summaries?.[id], message: m.messages?.[id] }))
  const done = steps.filter(s => FINAL.has(s.status)).length, engaged = steps.filter(s => s.status !== 'not_permitted').length
  const handoffs = result?.handoffs || m.handoffs || []
  return <div className="msg sarah-reply">
    <p className="route">{plan.route.method === 'gemini' ? <Badge tone="blue">Routed by Gemini</Badge> : plan.route.method === 'rules' ? <Badge tone="grey">Routed by rules</Badge> : null} {plan.route.why}</p>
    {steps.length > 0 && <div className="engage"><p className="engage-h"><b>{result ? 'Care agents engaged' : 'Engaging care agents'}</b><span>{done} of {steps.length} finished{engaged < steps.length ? ` · ${steps.length - engaged} not for your role` : ''}</span></p>
      <div className="meter" role="progressbar" aria-label="Agents finished" aria-valuemin={0} aria-valuemax={steps.length} aria-valuenow={done}><i style={{ width: `${steps.length ? done / steps.length * 100 : 0}%` }} /></div>
      <ol className="ssteps">{steps.map(s => <Step key={s.id} s={s} />)}</ol></div>}
    {handoffs.length > 0 && <div className="handoffs">{handoffs.map((h, i) => <p key={i}><b>{h.from}</b> <ArrowRight size={13} aria-label="hands to" /> <b>{h.to.join(', ')}</b>: {h.what}</p>)}</div>}
    {m.error && <Notice tone="red">{m.error}</Notice>}
    {result?.status && <StatusCard s={result.status} onDone={onDone} />}
    {result?.approval && <div className="approval"><p><ShieldCheck size={15} aria-hidden="true" /> <b>Needs human approval.</b> {result.approval.gates}</p>
      {result.approval.can_start ? <Btn small kind="primary" onClick={() => { onDone?.(); startWorkflow({ workflow: result.approval.workflow, session_id: result.approval.session_id }, true) }}>{result.approval.label}</Btn> : <p className="mute">{result.approval.who}</p>}</div>}
    {result && (result.status ? <details className="answers"><summary>What each agent answered</summary><p className="pre answer">{result.answer}</p></details> : <p className="pre answer">{result.answer}</p>)}
    {result && <small>Request {result.request_id} · {(result.duration_ms / 1000).toFixed(1)} s{me.screens.includes('audit') && <> · <button type="button" className="link" onClick={() => { onDone?.(); go('audit') }}>Audit trail</button></>}</small>}
  </div>
}

export function SarahChat({ onNavigate }) {
  const { me } = useApp(), head = me.scope === 'nursing', [log, setLog] = useState([]), [text, setText] = useState(''), [patient, setPatient] = useState(''), [busy, setBusy] = useState(false), end = useRef(null)
  useEffect(() => { end.current?.scrollIntoView({ block: 'nearest' }) }, [log, busy])
  const update = (i, v) => setLog(l => l.map((m, k) => k === i ? { ...m, ...(typeof v === 'function' ? v(m) : v) } : m))
  const ask = async request => {
    if (request.trim().length < 2 || busy) return
    const body = { text: request.trim(), ...(patient ? { [patient.startsWith('NUR') ? 'nurse_id' : 'patient_id']: patient } : {}) }
    setText(''); setBusy(true)
    const i = log.length + 1
    setLog(l => [...l, { me: true, text: request }, { pending: true }])
    try {
      const plan = await post('/sarah/plan', body)
      update(i, { pending: false, plan, live: Object.fromEntries(plan.agents.map(a => [a.id, a.permitted ? 'queued' : 'not_permitted'])), summaries: {}, messages: {}, handoffs: [] })
      if (plan.agents.length) {
        await stream('/sarah/run/stream', { ...body, agents: plan.agents.map(a => a.id) }, ev => {
          if (ev.event === 'step') update(i, m => ({ live: { ...m.live, [ev.id]: ev.status }, summaries: { ...m.summaries, [ev.id]: ev.summary ?? m.summaries[ev.id] }, messages: { ...m.messages, [ev.id]: ev.message ?? m.messages[ev.id] } }))
          else if (ev.event === 'handoff') update(i, m => ({ handoffs: [...m.handoffs, ev] }))
          else if (ev.event === 'result') update(i, { result: ev.data })
          else if (ev.event === 'error') update(i, { error: ev.message })
        })
      }
    } catch (e) { update(i, { pending: false, error: e.message }) } finally { setBusy(false) }
  }
  const valid = !patient || /^PAT\d{6}$/.test(patient) || (head && /^NUR\d{4,6}$/.test(patient))
  const idLabel = head ? 'Patient or nurse id (optional)' : 'Patient id (optional)'
  return <div className="sarah-chat">
    {!log.length && <><p className="hello">Hi {me.name.split(' ')[0]}. Give me a patient id, for example PAT000123, and I will engage every care agent and tell you where the patient is now, with links to follow the progress.{head && ' You oversee every nurse and the patients assigned to them: name a nurse, for example NUR00123, to review their caseload.'}</p>
      <ul className="roster" aria-label="Care agents">{CARE_AGENTS.map(([id, name]) => <li key={id} className={me.agents.includes(id) ? '' : 'off'}><b>{id}</b> {name}<small>{me.agents.includes(id) ? 'Available' : 'Not for your role'}</small></li>)}</ul>
      <div className="list try">{(head ? [...OVERSEE, ...TRY] : TRY).map(s => <button key={s} type="button" onClick={() => ask(s)}>{s}</button>)}</div></>}
    <div className="msgs">{log.map((m, i) => m.me ? <div key={i} className="msg me">{m.text}</div> : m.pending ? <div key={i} className="msg" role="status">Sarah is choosing the agents</div> : <Reply key={i} m={m} onDone={onNavigate} />)}<div ref={end} /></div>
    <form onSubmit={e => { e.preventDefault(); if (valid) ask(text || patient) }}>
      <input aria-label={idLabel} className="pid" value={patient} maxLength={9} placeholder={idLabel} onChange={e => setPatient(e.target.value.toUpperCase().trim())} aria-invalid={!valid} />
      <div className="row"><input aria-label="Ask Sarah" value={text} maxLength={600} onChange={e => setText(e.target.value)} placeholder="A patient id, or a question, for example: status of PAT000123" /><Btn kind="primary" icon={Send} type="submit" busy={busy} disabled={(text.trim().length < 2 && !patient) || !valid}>Ask</Btn></div>
      {!valid && <small className="bad">{head ? 'Use the form PAT000123 or NUR00123.' : 'Use the form PAT000123.'}</small>}
    </form>
  </div>
}
