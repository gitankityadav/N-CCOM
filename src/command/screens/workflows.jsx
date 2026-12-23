import React, { useEffect, useMemo, useState } from 'react'
import { Bot, Check, ChevronLeft, Circle, Clock, Loader2, Play, UserCheck, X, Zap } from 'lucide-react'
import { ago, ms, post, useApi, when, words } from '../api'
import { Act, Badge, Btn, Card, Dl, Empty, Field, Load, Modal, Needs, Notice, PRESETS, Page, Select, Table, Tabs, useApp } from '../ui'

export const FLOW = {
  DEVICE_FAILURE: ['Report a device failure', 'Agents check the device, patient, replacement and service options. Biomedical approves the plan. The nurse confirms at the bedside.'],
  DEVICE_RECALL: ['Respond to a recall', 'Agents match the recall, find a replacement and book the inspection. The device stays in quarantine.'],
  WEATHER_DISRUPTION: ['Respond to weather', 'Agents check shipments and home visits. Logistics and the care coordinator each approve their part.'],
  MISSED_THERAPY: ['Recover a missed session', 'Agents check adherence, risk and nurse match. The coordinator approves the recovery session.'],
  EQUIPMENT_REQUEST: ['Request equipment', 'Agents screen devices for this patient. An approver allocates one and the nurse confirms it.'],
}

/* ---------------------------------------------------------------- start form */
export function StartWorkflow({ initial, onClose }) {
  const { me, startWorkflow } = useApp()
  const [flow, setFlow] = useState(initial.workflow || me.start[0])
  const [v, setV] = useState({ failure_type: 'Performance degradation', severity: 'High', preset: '', device_type: 'Infusion Pump', unit: 'ICU', hospital_id: me.hospital?.hospital_id || '', ...initial })
  const set = k => x => setV(s => ({ ...s, [k]: x }))
  const [busy, setBusy] = useState(false)
  const src = { DEVICE_FAILURE: '/devices', DEVICE_RECALL: '/recalls', WEATHER_DISRUPTION: '/hospitals', MISSED_THERAPY: '/gaps/care', EQUIPMENT_REQUEST: '/patients' }[flow]
  const q = useApi(src)
  const opts = useMemo(() => {
    const d = q.data
    if (!d || q.loading && q.path !== src) return null
    if (flow === 'DEVICE_FAILURE') return d.rows?.filter(x => me.role !== 'Nurse' || x.mine || x.device_id === v.device_id).map(x => [x.device_id, `${x.device_type} ${x.device_id} · ${x.zone_label}${x.ready ? '' : ` · ${x.blocks[0]}`}`])
    if (flow === 'DEVICE_RECALL') return d.rows?.filter(x => x.status !== 'Closed').map(x => [x.recall_case_id, `${x.recall_case_id} · ${x.device_type} ${x.device_id} · ${x.severity}${x.with_patient ? ' · with a patient' : ''}`])
    if (flow === 'WEATHER_DISRUPTION') return d.rows?.map(x => [x.hospital_id, `${x.hospital_name}, ${x.city}`])
    if (flow === 'MISSED_THERAPY') return d.rows?.find?.(g => g.code === 'care_missed_session')?.evidence.map(e => [e.id, e.label])
    return d.rows?.map(x => [x.patient_id, `${x.name} · ${x.patient_id} · ${x.acuity_level}`])
  }, [q.data, flow, src])
  const key = { DEVICE_FAILURE: 'device_id', DEVICE_RECALL: 'recall_case_id', WEATHER_DISRUPTION: 'hospital_id', MISSED_THERAPY: 'session_id', EQUIPMENT_REQUEST: 'patient_id' }[flow]
  useEffect(() => { if (opts?.length && !opts.some(o => o[0] === v[key])) set(key)(opts[0][0]) }, [opts, key])
  const body = { DEVICE_FAILURE: ['device_id', 'failure_type', 'severity', 'description'], DEVICE_RECALL: ['recall_case_id'], WEATHER_DISRUPTION: ['hospital_id', 'preset'], MISSED_THERAPY: ['session_id'], EQUIPMENT_REQUEST: ['patient_id', 'device_type', 'unit', 'description'] }[flow]
  const label = { device_id: 'Device', recall_case_id: 'Recall', hospital_id: 'Hospital', session_id: 'Missed session', patient_id: 'Patient' }[key]
  return <Modal title={FLOW[flow][0]} sub={FLOW[flow][1]} onClose={onClose} foot={<><Btn onClick={onClose}>Cancel</Btn><Btn kind="primary" icon={Play} busy={busy} disabled={!opts?.length || !v[key]} onClick={async () => {
    setBusy(true); await startWorkflow({ workflow: flow, ...Object.fromEntries(body.map(k => [k, v[k]]).filter(([, x]) => x)) }, true); setBusy(false); onClose()
  }}>Start</Btn></>}>
    {!initial.workflow && me.start.length > 1 && <Field label="Workflow"><Select value={flow} onChange={setFlow} options={me.start.map(w => [w, FLOW[w][0]])} /></Field>}
    <Load q={q}>{() => opts?.length ? <Field label={label}><Select value={v[key] || ''} onChange={set(key)} options={opts} /></Field> : opts ? <Empty>No {label.toLowerCase()} is available for this workflow.</Empty> : null}</Load>
    {flow === 'DEVICE_FAILURE' && <div className="two"><Field label="What failed"><Select value={v.failure_type} onChange={set('failure_type')} options={['Battery degradation', 'Connectivity loss', 'Temperature threshold', 'Performance degradation', 'Does not power on']} /></Field><Field label="Severity"><Select value={v.severity} onChange={set('severity')} options={['Critical', 'High', 'Medium']} /></Field></div>}
    {flow === 'EQUIPMENT_REQUEST' && <div className="two"><Field label="Equipment"><Select value={v.device_type} onChange={set('device_type')} options={['Infusion Pump', 'Patient Monitor', 'Ventilator', 'Defibrillator', 'Ultrasound']} /></Field><Field label="Needed in"><Select value={v.unit} onChange={set('unit')} options={['ICU', 'Cardiology', 'Med-Surg', 'OR', 'Radiology', 'ED']} /></Field></div>}
    {body.includes('description') && <Field label="Notes, optional" hint="Do not enter patient identifiers."><textarea rows={2} maxLength={500} value={v.description || ''} onChange={e => set('description')(e.target.value)} /></Field>}
    {flow === 'WEATHER_DISRUPTION' && <Field label="Weather source" hint="A demonstration preset is labelled as such in the record."><Select value={v.preset} onChange={set('preset')} options={PRESETS.filter(p => p[0] !== 'clear')} /></Field>}
  </Modal>
}

/* ---------------------------------------------------------------- list */
export function Workflows() {
  const { params, me, startWorkflow } = useApp()
  return params.run ? <Run id={params.run} key={params.run} /> : <Page title="Task flow" sub="Every request, the agents working on it and the decisions people made" right={me.start.length > 0 && <Btn kind="primary" icon={Play} onClick={() => startWorkflow({})}>Start a workflow</Btn>}><Waiting /><RunList /></Page>
}

function Waiting() {
  const q = useApi('/approvals', { poll: 6000 }), { me } = useApp()
  if (!me.gates.length) return null
  return <Load q={q}>{d => <Needs title="Waiting for you" sub="Decisions your role can make" items={d.rows.map(a => ({ title: a.title, note: `${a.run_title} · asked ${ago(a.requested_at)}`, tone: 'amber', run_id: a.run_id, action: 'Decide' }))} />}</Load>
}

export function RunList({ title = 'All workflows', only }) {
  const { go } = useApp(), [tab, setTab] = useState('')
  const q = useApi('/workflows', { poll: 6000 })
  return <Load q={q}>{d => {
    const all = d.rows.filter(r => !only || only(r)), rows = all.filter(r => !tab || r.status === tab), n = s => all.filter(r => r.status === s).length
    return <Card title={title} right={<Tabs label="Status" value={tab} onChange={setTab} items={[['', 'All', all.length], ['running', 'Running', n('running')], ['awaiting_approval', 'Waiting', n('awaiting_approval')], ['completed', 'Completed', n('completed')], ['failed', 'Stopped', n('failed')], ['rejected', 'Rejected', n('rejected')]]} />}>
      <Table rows={rows} keyOf={r => r.run_id} onRow={r => go('workflows', { run: r.run_id })} empty="No workflow here yet." cols={[
        { h: 'Workflow', r: r => <><b>{r.title}</b><small>{d.names[r.workflow]} · {r.run_id}</small></> }, { h: 'Status', r: r => <Badge value={r.status}>{STATUS[r.status]}</Badge> }, { h: 'Current step', r: r => r.error || r.step },
        { h: 'Progress', r: r => <Progress at={r.status === 'completed' ? d.sizes[r.workflow] : r.position} of={d.sizes[r.workflow]} /> }, { h: 'Started by', r: r => <>{r.started_by}<small>{ago(r.created_at)}</small></> }]} /></Card>
  }}</Load>
}
const Progress = ({ at, of }) => <span className="prog" title={`${at} of ${of} steps`}><i style={{ width: `${at / of * 100}%` }} /><b>{at}/{of}</b></span>
export const STATUS = { running: 'Running', awaiting_approval: 'Waiting for a person', completed: 'Completed', failed: 'Stopped', rejected: 'Rejected' }

/* ---------------------------------------------------------------- one run */
function Run({ id }) {
  const { go, me } = useApp()
  const [live, setLive] = useState(true)
  const q = useApi(`/workflows/${id}`, { poll: live ? 1500 : 0 })
  const d = q.data
  useEffect(() => { if (d) setLive(['running', 'awaiting_approval'].includes(d.status)) }, [d?.status])
  const back = <Btn icon={ChevronLeft} onClick={() => go('workflows')}>All workflows</Btn>
  if (!d) return <Page title="Workflow" right={back}><Load q={q}>{() => null}</Load></Page>
  const done = d.timeline.filter(s => ['completed', 'degraded', 'skipped', 'rejected'].includes(s.status)).length
  const again = d.status === 'failed' && me.start.includes(d.workflow)
  return <Page title={d.title} sub={`${d.name} · ${d.run_id}`} right={back}>
    {q.error && <Notice tone="red">{q.error.message}</Notice>}
    <section className="hero"><div><Badge value={d.status}>{STATUS[d.status]}</Badge><h2>{d.status === 'awaiting_approval' ? d.approvals.find(a => a.status === 'pending')?.title : d.status === 'running' ? d.timeline.find(s => s.status === 'running')?.title || 'Moving to the next step' : d.status === 'completed' ? 'All steps are complete' : d.error}</h2><p>Started by {d.started_by} · {when(d.created_at)}</p></div>
      <div className="hero-n"><b>{done}</b><span>of {d.timeline.length} steps</span></div><div className="rail">{d.timeline.map(s => <i key={s.seq} className={s.status} title={`${s.title}: ${words(s.status)}`} />)}</div></section>
    {d.approvals.filter(a => a.status === 'pending').map(a => <Decision key={a.approval_id} a={a} onDone={q.reload} />)}
    {again && <Notice tone="red" action={<Restart d={d} />}>This workflow stopped. No partial change was kept from the failed step. Start a new one when the cause is fixed.</Notice>}
    {d.result && <Outcome r={d.result} />}
    <div className="split"><Card title="Activity timeline" sub="Recorded steps, in order. Times are measured, not simulated."><ol className="line">{d.timeline.map(s => <StepRow key={s.seq} s={s} />)}</ol></Card>
      <div className="stack"><Card title="Request"><Dl items={[['Subject', d.subject_id], ['Hospital', d.hospital_id || 'Several'], d.patient_id && ['Patient', d.patient_id], ['Requested by', `${d.started_by}`], ['Last change', when(d.updated_at)], d.weather && ['Weather source', d.weather.label]]} /></Card>
        {d.approvals.some(a => a.status !== 'pending') && <Card title="Decisions">{d.approvals.filter(a => a.status !== 'pending').map(a => <div key={a.approval_id} className="dec"><Badge value={a.status} /><b>{a.title}</b><span>{a.decided_by} · {when(a.decided_at)}</span>{Object.entries(a.choice || {}).map(([k, x]) => x && <small key={k}>{words(k)}: {x}</small>)}{a.note && <small>“{a.note}”</small>}</div>)}</Card>}
        <Card title="Audit record" sub={`${d.audit.length} entries`}><ul className="audit">{d.audit.map((a, i) => <li key={i}><b>{words(a.action)}</b><span>{a.entity_id}</span><small>{a.performed_by} · {when(a.event_datetime_utc)}</small></li>)}</ul></Card></div></div>
  </Page>
}

function Restart({ d }) {
  const { startWorkflow } = useApp(), f = { DEVICE_FAILURE: 'device_id', DEVICE_RECALL: 'recall_case_id', WEATHER_DISRUPTION: 'hospital_id', MISSED_THERAPY: 'session_id', EQUIPMENT_REQUEST: 'patient_id' }[d.workflow]
  return <Btn small onClick={() => startWorkflow({ workflow: d.workflow, [f]: d.workflow === 'EQUIPMENT_REQUEST' ? d.patient_id : d.subject_id })}>Start again</Btn>
}
const Outcome = ({ r }) => r.outcomes?.length > 0 && <Card title="Outcome" className="good"><ul className="plain">{r.outcomes.map((x, i) => <li key={i}>{x}</li>)}</ul></Card>

const ICON = { completed: Check, degraded: Check, running: Loader2, waiting: Clock, awaiting_approval: Clock, failed: X, rejected: X, pending: Circle, not_run: Circle, skipped: Circle }
function StepRow({ s }) {
  const [open, setOpen] = useState(false), I = ICON[s.status] || Circle, K = s.kind === 'human' ? UserCheck : s.kind === 'action' ? Zap : Bot
  const has = s.output && !s.output.restricted && (s.output.findings?.length || s.output.evidence?.length || s.output.missing?.length || s.output.recommendations?.length) || s.reasoning
  return <li className={`st ${s.status}`}><span className="st-i"><I size={14} className={s.status === 'running' ? 'spin' : ''} /></span><div>
    <div className="row between"><span><K size={14} /> <b>{s.title}</b> <code>{s.agent_id}</code></span><span className="mute">{s.status === 'pending' ? 'Not started' : s.status === 'not_run' ? 'Did not run' : s.status === 'running' ? 'Working' : s.status === 'skipped' ? 'Not needed' : ms(s.duration_ms)}</span></div>
    {s.output?.summary && <p>{s.output.summary}</p>}{s.error && <p className="err">{s.error}</p>}
    {s.output?.restricted && <small>Details are limited to the care team.</small>}
    {has && <button type="button" className="link" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? 'Hide' : 'Show'} evidence</button>}{open && <Output o={s.output || {}} r={s.reasoning} />}</div></li>
}

export function Output({ o, r }) {
  const ref = id => o.evidence?.find(e => e.ref === id)
  return <div className="out">
    {o.findings?.length > 0 && <ul className="plain">{o.findings.map((x, i) => <li key={i}>{x}</li>)}</ul>}
    {o.recommendations?.length > 0 && <><h4>Recommended</h4><ul className="plain">{o.recommendations.map((x, i) => <li key={i}>{x}</li>)}</ul></>}
    {o.evidence?.length > 0 && <><h4>Evidence</h4><div className="ev">{o.evidence.map(e => <span key={e.ref}><code>{e.ref}</code>{e.label}<b>{String(e.value)}</b><small>{e.source}{e.record_id ? ` · ${e.record_id}` : ''}</small></span>)}</div></>}
    {o.missing?.length > 0 && <Notice tone="amber"><b>Missing:</b> {o.missing.join('; ')}</Notice>}
    {r && <Reasoning r={r} refOf={ref} options={o.options} />}</div>
}
/* Gemini's reasoning over the agent's evidence. Shown only when Gemini really answered; otherwise the reason it did not. */
function Reasoning({ r, refOf, options = [] }) {
  if (r.status !== 'available') return <Notice tone="amber">{r.message}{r.error_code ? ` (${words(r.error_code)})` : ''}</Notice>
  const opt = id => options.find(x => x.id === id), order = id => options.findIndex(x => x.id === id) + 1
  const tokens = r.cached ? 'answer reused from cache, no tokens' : [r.input_tokens != null && `${r.input_tokens} in`, r.output_tokens != null && `${r.output_tokens} out`, r.thinking_tokens ? `${r.thinking_tokens} thinking` : null].filter(Boolean).join(' · ')
  return <div className="gem"><h4>Gemini reasoning <small>{r.model}{r.tier === 'light' ? ' (light tier)' : ''} · confidence {r.confidence}{r.latency_ms && !r.cached ? ` · ${ms(r.latency_ms)}` : ''}{tokens ? ` · ${tokens}` : ''}</small></h4><p>{r.summary}</p>
    {r.ranked_options?.length > 0 && <><h4>Gemini's priority among the eligible options</h4><ol className="plain">{r.ranked_options.map(x => <li key={x.option_id}><b>{opt(x.option_id)?.label || x.option_id}</b>{order(x.option_id) ? <small> rules' position {order(x.option_id)}</small> : null}: {x.rationale}</li>)}</ol><small className="mute">Gemini can reorder only the options the rules made eligible. The approval step still shows every eligible option.</small></>}
    <ul className="plain">{r.key_factors?.map((f, i) => <li key={i}><code>{f.evidence_ref}</code> {refOf(f.evidence_ref)?.label}: {f.why_it_matters}</li>)}</ul>{r.considerations?.length > 0 && <p>{r.considerations.join(' ')}</p>}<p><b>Suggested next step:</b> {r.suggested_next_step}</p></div>
}

function Decision({ a, onDone }) {
  const p = a.proposal, { me } = useApp()
  const [v, setV] = useState(() => Object.fromEntries((p.fields || []).map(f => [f.name, f.default ?? ''])))
  const [checks, setChecks] = useState([]), [note, setNote] = useState('')
  const all = checks.filter(Boolean).length === (p.checklist?.length || 0), ready = all && (p.fields || []).every(f => !f.required || v[f.name])
  const send = approve => async () => { await post(`/approvals/${a.approval_id}/decide`, { approve, choice: approve ? v : {}, note, checklist_confirmed: all }); await onDone() }
  return <Card className="decide" title={a.title} sub={`Asked ${ago(a.requested_at)} · owner: ${a.roles.map(words).join(' or ')}`} right={<Badge tone="amber">Decision needed</Badge>}>
    <p className="lead">{p.summary}</p>
    {p.table?.length > 0 && <PlanTable rows={p.table} />}
    {p.effects?.length > 0 && <div className="fx"><h4>If approved</h4><ul className="plain">{p.effects.map(x => <li key={x}>{x}</li>)}</ul></div>}
    {a.can_decide ? <><div className="two">{(p.fields || []).map(f => <Field key={f.name} label={f.label}><Select value={v[f.name]} onChange={x => setV({ ...v, [f.name]: x })} options={f.options.map(o => [o.value, o.label])} /></Field>)}</div>
      {(p.checklist || []).map((x, i) => <label key={x} className="tick"><input type="checkbox" checked={!!checks[i]} onChange={e => { const c = [...checks]; c[i] = e.target.checked; setChecks(c) }} />{x}</label>)}
      <Field label="Note" hint="Needed when you reject."><input value={note} maxLength={500} onChange={e => setNote(e.target.value)} /></Field>
      <div className="row"><Act kind="primary" icon={Check} disabled={!ready} run={send(true)} done="Approved. The workflow continues.">Approve</Act><Act kind="danger" icon={X} disabled={note.trim().length < 3} run={send(false)} done="Rejected. Nothing was changed.">Reject</Act></div></>
      : <Notice tone="blue">Waiting for {a.roles.map(r => ({ Nurse: 'the assigned nurse' }[r] || `the ${r}`)).join(' or ')}. {me.persona} cannot make this decision.</Notice>}
  </Card>
}
function PlanTable({ rows }) {
  const ship = 'shipment_id' in rows[0]
  return <Table rows={rows} cols={ship ? [{ h: 'Shipment', r: r => <><b>{r.item}</b><small>{r.shipment_id}</small></> }, { h: 'Priority', r: r => <Badge value={r.priority} /> }, { h: 'Now', r: r => <>{r.from}<small>{r.km_now} km · {r.status}</small></> }, { h: 'Alternative', r: r => r.alt ? <>{r.alt}<small>{r.alt_km} km · stock {r.alt_stock}</small></> : 'None found' }, { h: 'Proposed', r: r => <b>{words(r.action)}</b> }]
    : [{ h: 'Visit', r: r => <><b>{r.name || r.patient_id}</b><small>{r.session_id}</small></> }, { h: 'When', r: r => when(r.at) }, { h: 'Acuity', r: r => r.acuity && <Badge value={r.acuity} /> }, { h: 'Weather', r: r => r.level && <Badge value={r.level} /> }, { h: 'Proposed', r: r => <b>{words(r.action || r.proposed)}</b> }]} />
}

/* ---------------------------------------------------------------- operations and missions */
const useGrouped = (rows, k) => useMemo(() => { const m = {}; (rows || []).forEach(r => (m[r[k]] ||= []).push(r)); return m }, [rows, k])
export function Operations() {
  const { go } = useApp(), q = useApi('/workflows', { poll: 6000 }), g = useGrouped(q.data?.rows, 'status')
  return <Page title="Operations" sub="Live work by state"><Load q={q}>{d => <div className="kanban">{Object.keys(STATUS).map(s => <section key={s}><h3>{STATUS[s]}<em>{g[s]?.length || 0}</em></h3>{(g[s] || []).slice(0, 20).map(r => <button type="button" key={r.run_id} className="kcard" onClick={() => go('workflows', { run: r.run_id })}><b>{r.title}</b><span>{r.error || r.step}</span><Progress at={s === 'completed' ? d.sizes[r.workflow] : r.position} of={d.sizes[r.workflow]} /><small>{ago(r.updated_at)}</small></button>)}{!g[s] && <p className="mute">None</p>}</section>)}</div>}</Load><Waiting /></Page>
}

export function Missions() {
  const { me, startWorkflow, params, go } = useApp()
  const q = useApi('/workflows', { poll: 5000 }), [sel, setSel] = useState(params.sel || '')
  const device = r => ['DEVICE_FAILURE', 'DEVICE_RECALL', 'EQUIPMENT_REQUEST'].includes(r.workflow)
  const rows = q.data?.rows.filter(device) || [], cur = sel || rows[0]?.run_id
  const live = useApi(cur ? `/workflows/${cur}` : null, { poll: 2500 })
  const starts = me.start.filter(w => ['DEVICE_FAILURE', 'DEVICE_RECALL', 'EQUIPMENT_REQUEST'].includes(w))
  return <Page title="Device missions" sub="Each device problem from detection to verified outcome" right={starts.map(w => <Btn key={w} kind={w === starts[0] ? 'primary' : ''} icon={Play} onClick={() => startWorkflow({ workflow: w })}>{FLOW[w][0]}</Btn>)}>
    <Load q={q}>{() => rows.length ? <div className="split rev"><Card title="Missions" sub={`${rows.length} in your scope`}><div className="list">{rows.slice(0, 40).map(r => <button key={r.run_id} type="button" className={r.run_id === cur ? 'on' : ''} onClick={() => setSel(r.run_id)}><b>{r.title}</b><Badge value={r.status}>{STATUS[r.status]}</Badge><small>{ago(r.updated_at)}</small></button>)}</div></Card>
      <Load q={live}>{d => <Card title={d.title} sub={d.run_id} right={<Btn kind="primary" onClick={() => go('workflows', { run: d.run_id })}>{d.approvals.some(a => a.can_decide) ? 'Decide' : 'Open'}</Btn>}>
        <div className="pipe">{d.timeline.map(s => <div key={s.seq} className={`node ${s.kind} ${s.status}`}><i>{s.agent_id}</i><span>{s.title}</span></div>)}</div><p className="foot">Circles are agents, diamonds are human decisions, squares change records.</p>
        <h4>Agent log</h4><ul className="log">{d.timeline.filter(s => s.output?.summary || s.error).slice(-7).map(s => <li key={s.seq}><code>{s.agent_id}</code>{s.error || s.output.summary}</li>)}</ul></Card>}</Load></div>
      : <Card><Empty>No device mission yet.</Empty></Card>}</Load></Page>
}
