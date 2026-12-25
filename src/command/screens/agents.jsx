import React, { useEffect, useMemo, useRef, useState } from 'react'
import { Bot, Play, Send } from 'lucide-react'
import { ago, call, ms, post, useApi, words } from '../api'
import { Badge, Btn, Card, Dl, Empty, Field, Load, Modal, Notice, Page, SearchBox, Select, Tabs, useApp, PRESETS } from '../ui'
import { Output } from './workflows'

const LABEL = { patient_id: 'Patient id', device_id: 'Device id', hospital_id: 'Hospital id', session_id: 'Session id', ticket_id: 'Ticket id', recall_case_id: 'Recall id', run_id: 'Workflow id', text: 'Request', preset: 'Weather source' }
const HINT = { patient_id: 'PAT000000', device_id: 'DEV000000', hospital_id: 'HOSP0000', run_id: 'RUN-…', text: 'Describe the request' }

/** Workspace for one agent: inputs, a live state line, evidence, Gemini explanation and limits. */
export function AgentPanel({ id, preset = {}, auto }) {
  const { me } = useApp(), list = useApi('/agents'), a = list.data?.rows.find(x => x.id === id)
  const [v, setV] = useState(preset), [state, setState] = useState('idle'), [res, setRes] = useState(null), [t, setT] = useState(0), live = useRef(true)
  const pats = useApi(a?.inputs.includes('patient_id') && !preset.patient_id && me.screens.some(s => ['patients', 'care-plans'].includes(s)) ? '/patients' : null)
  const devs = useApi(a?.inputs.includes('device_id') && !preset.device_id && me.screens.some(s => ['tracker', 'asset-health', 'missions', 'gis', 'twin3d'].includes(s)) ? '/devices' : null)
  const runs = useApi(a?.inputs.includes('run_id') && !preset.run_id ? '/workflows' : null)
  const lists = { patient_id: pats.data?.rows.map(p => [p.patient_id, `${p.name} · ${p.patient_id}`]), device_id: devs.data?.rows.map(d => [d.device_id, `${d.device_type} ${d.device_id}`]), run_id: runs.data?.rows.map(r => [r.run_id, r.title]), preset: PRESETS }
  const run = async () => {
    setState('running'); setRes(null); setT(0)
    try { const r = await call(`/agents/${id}/run`, { method: 'POST', body: Object.fromEntries(Object.entries(v).filter(([, x]) => x)) }); if (live.current) { setRes(r); setState(r.status) } } catch (e) { if (live.current) { setRes({ error: e.message }); setState('failed') } }
  }
  useEffect(() => { live.current = true; if (auto) run(); return () => { live.current = false } }, [])
  useEffect(() => { if (state !== 'running') return; const s = Date.now(), i = setInterval(() => setT(Date.now() - s), 200); return () => clearInterval(i) }, [state])
  if (!a) return <Load q={list}>{() => <Notice tone="red">This agent is not available.</Notice>}</Load>
  const missing = a.required && !v[a.required]
  return <div className="agent"><div className="row between"><div><b><Bot size={16} /> {a.name}</b> <code>{a.id}</code><small>{a.responsibility}</small></div><span role="status"><Badge tone={{ idle: 'grey', running: 'blue', completed: 'teal', degraded: 'amber', failed: 'red' }[state]}>{{ idle: 'Not run yet', running: `Working, ${ms(t)}`, completed: 'Completed', degraded: 'Completed with rules only', failed: 'Failed' }[state]}</Badge></span></div>
    <form className="row end wrap" onSubmit={e => { e.preventDefault(); run() }}>{a.inputs.filter(k => !(k in preset)).map(k => <Field key={k} label={`${LABEL[k]}${k === a.required ? '' : ', optional'}`}>{lists[k]?.length ? <Select value={v[k] || ''} onChange={x => setV({ ...v, [k]: x })} options={k === 'preset' ? PRESETS : [['', k === a.required ? 'Choose' : 'All in my scope'], ...lists[k]]} /> : <input value={v[k] || ''} maxLength={k === 'text' ? 1000 : 40} placeholder={HINT[k]} onChange={e => setV({ ...v, [k]: k === 'text' ? e.target.value : e.target.value.toUpperCase().trim() })} />}</Field>)}
      <Btn kind="primary" icon={Play} type="submit" busy={state === 'running'} disabled={!a.mine || missing}>{res ? 'Run again' : 'Run agent'}</Btn></form>
    {!a.mine && <Notice>Your role cannot run this agent. It serves: {a.personas.join(', ') || 'the workflow engine only'}.</Notice>}
    {res?.error && <Notice tone="red">{res.error}</Notice>}
    {res?.output && <><p className="lead">{res.output.summary}</p><Output o={res.output} r={res.reasoning} /><p className="foot">Finished in {ms(res.duration_ms)} · execution {res.step_id} · {a.boundary}</p></>}</div>
}

export function Atlas() {
  const q = useApi('/agents'), { params, go } = useApp(), [tab, setTab] = useState('mine'), [text, setText] = useState('')
  const dom = { CARE: 'Care', DEVICE: 'Device', SHARED: 'Shared' }
  return <Page title="Agent atlas" sub="What each agent does, what it reads and where it stops"><Load q={q}>{d => {
    const rows = d.rows.filter(a => (tab === 'all' || (tab === 'mine' ? a.mine : a.domain === tab)) && `${a.id} ${a.name} ${a.responsibility}`.toLowerCase().includes(text.toLowerCase())), open = d.rows.find(a => a.id === params.agent)
    return <>{d.ai.state !== 'connected' && <Notice tone="amber">{d.ai.state === 'not_configured' ? 'Gemini is not configured. Agents return rule-based results from your records and say so.' : d.ai.state === 'configured_untested' ? 'Gemini is configured and has not been used since the server started.' : 'Gemini did not answer the last call. Agents fall back to rule-based results.'}</Notice>}
      <div className="row between wrap"><Tabs value={tab} onChange={setTab} items={[['mine', 'For my role', d.rows.filter(a => a.mine).length], ['all', 'All', d.rows.length], ...[...new Set(d.rows.map(a => a.domain))].map(x => [x, dom[x] || words(x)])]} /><SearchBox value={text} onChange={setText} placeholder="Find an agent" /></div>
      <div className="cards">{rows.map(a => <button key={a.id} type="button" className="agent-c" onClick={() => go('atlas', { agent: a.id })}><div className="row between"><code>{a.id}</code><Badge tone={a.mode.startsWith('degraded') ? 'amber' : a.reasoning ? 'blue' : 'grey'}>{a.reasoning ? (a.mode.startsWith('degraded') ? 'Rules only now' : `Rules + Gemini${a.tier === 'light' ? ' (light)' : ''}`) : 'Rules by design'}</Badge></div><b>{a.name}</b><span>{a.responsibility}</span><small>{a.runs ? `${a.runs} runs · last ${ago(a.last_at)}` : 'Not run yet'}</small></button>)}</div>{!rows.length && <Empty>No agent matches.</Empty>}
      {open && <Modal wide title={open.name} sub={`${open.id} · ${dom[open.domain] || open.domain}`} onClose={() => go('atlas')}><div className="stack"><AgentPanel id={open.id} /><Dl items={[['Gemini task', open.reasoning ? `${open.brief} Model: ${open.model || 'not set'}${open.tier === 'light' ? ' (light tier)' : ''}.` : 'None. This agent is deterministic by design.'], ['Reads', open.tables.join(', ') || 'Outputs of other agents'], ['Works with', open.uses.join(', ') || 'None'], ['Serves', open.personas.join(', ') || 'Workflow engine'], ['Limit', open.boundary], ['Average time', ms(open.avg_ms)], ['Failed runs', open.failed || 0]]} /></div></Modal>}</> }}</Load></Page>
}

/* Hand-offs shown here are recorded steps from the database, replayed in order. Nothing is invented for effect. */
export function Swarm() {
  const q = useApi('/agents'), act = useApi('/agents/activity', { poll: 3000 }), { go } = useApp(), [run, setRun] = useState(''), one = useApi(run ? `/agents/activity?run_id=${run}` : null, { poll: 3000 })
  const steps = (run ? one.data : act.data)?.rows || [], [i, setI] = useState(-1)
  const agents = q.data?.rows || [], pos = useMemo(() => Object.fromEntries(agents.map((a, k) => { const t = k / agents.length * 2 * Math.PI - Math.PI / 2; return [a.id, [320 + Math.cos(t) * 250, 285 + Math.sin(t) * 235]] })), [agents])
  const chain = steps.filter(s => pos[s.agent_id]), links = chain.slice(1).map((s, k) => [chain[k], s]).filter(([a, b]) => a.run_id === b.run_id && a.agent_id !== b.agent_id)
  useEffect(() => { if (i < 0) return; if (i >= links.length) { setI(-1); return } const t = setTimeout(() => setI(i + 1), 650); return () => clearTimeout(t) }, [i, links.length])
  const running = new Set(steps.filter(s => s.status === 'running').map(s => s.agent_id)), seen = new Set(chain.map(s => s.agent_id)), shown = i < 0 ? links : links.slice(0, i + 1)
  const names = [...new Map((act.data?.rows || []).map(s => [s.run_id, s.run_title])).entries()].reverse()
  return <Page title="Agent swarm" sub="Recorded hand-offs between agents in your scope" right={<><Select aria-label="Workflow" value={run} onChange={x => { setRun(x); setI(-1) }} options={[['', 'Latest activity'], ...names]} /><Btn icon={Play} disabled={!links.length || i >= 0} onClick={() => setI(0)}>Replay</Btn></>}>
    <Load q={q}>{() => <div className="split"><Card><svg className="swarm" viewBox="0 0 640 570" role="group" aria-label="Agents and hand-offs">{shown.map(([a, b], k) => { const [x, y] = pos[a.agent_id], [u, w] = pos[b.agent_id]; return <path key={b.step_id} d={`M${x},${y} Q320,285 ${u},${w}`} className={k === shown.length - 1 ? 'last' : ''} /> })}
      {agents.map(a => { const [x, y] = pos[a.id]; return <g key={a.id} role="button" tabIndex={0} aria-label={a.name} className={`n ${a.domain} ${seen.has(a.id) ? 'seen' : ''} ${running.has(a.id) ? 'run' : ''}`} onClick={() => go('atlas', { agent: a.id })} onKeyDown={e => e.key === 'Enter' && go('atlas', { agent: a.id })}><circle cx={x} cy={y} r="22" /><text x={x} y={y + 5}>{a.id}</text><title>{a.name}</title></g> })}
      <text x="320" y="280" className="mid">{steps.length ? `${chain.length} steps` : 'No activity yet'}</text><text x="320" y="302" className="mid s">{running.size ? 'Working now' : steps.length ? `Last ${ago(steps.at(-1).started_at)}` : 'Start a workflow'}</text></svg></Card>
      <Card title="Stream" sub="Newest first">{steps.length ? <ul className="log">{[...steps].reverse().map(s => <li key={s.step_id}><code>{s.agent_id}</code><div><b>{s.title}</b> <Badge value={s.status} /><p>{s.summary}</p><button type="button" className="link" onClick={() => go('workflows', { run: s.run_id })}>{s.run_title}</button> <small>{ago(s.started_at)}</small></div></li>)}</ul> : <Empty>No recorded step in your scope.</Empty>}</Card></div>}</Load></Page>
}

const ASK = { default: ['What is waiting for a decision?', 'Which devices are not ready?', 'Are any recalls open?'], 'Logistics Manager': ['Which stock is below the reorder point?', 'Are any shipments delayed?', 'What is the weather risk for deliveries?'], 'Vendor Service Manager': ['Which work orders are close to their SLA?', 'Which recalls are open?', 'Which devices are likely to fail?'], 'Patient Care Coordinator': ['Which sessions were missed?', 'Are any visits at risk from weather?', 'What is waiting for a decision?'], Administrator: ['How many workflows are running?', 'Are there data quality problems?', 'What does the audit record show?'] }
export function Ask() {
  const { me, go } = useApp(), [log, setLog] = useState([]), [text, setText] = useState(''), [busy, setBusy] = useState(false), end = useRef(null)
  useEffect(() => { end.current?.scrollIntoView({ block: 'nearest' }) }, [log, busy])
  const ask = async question => {
    if (!question.trim() || busy) return
    const history = log.filter(m => m.text).slice(-6).map(m => ({ role: m.me ? 'user' : 'assistant', content: m.text })); setLog(l => [...l, { me: true, text: question }]); setText(''); setBusy(true)
    try { const r = await post('/ask', { question, history }); setLog(l => [...l, { text: r.answer, ...r }]) } catch (e) { setLog(l => [...l, { error: e.message }]) } finally { setBusy(false) }
  }
  return <Page title="Ask Care Compass" sub="Answers come from agents reading records you are allowed to see"><div className="split"><Card className="chat"><div className="msgs">{!log.length && <Empty>Ask about decisions, devices, recalls, work orders, supplies or visits. Add a patient or device id for one record.</Empty>}
    {log.map((m, i) => m.me ? <div key={i} className="msg me">{m.text}</div> : m.error ? <Notice key={i} tone="red">{m.error}</Notice> : <div key={i} className="msg"><p className="pre">{m.text}</p>{m.note && <small>{m.note}</small>}<div className="row wrap"><Badge tone={m.mode === 'gemini' ? 'blue' : 'grey'}>{m.mode === 'gemini' ? 'Gemini with agent tools' : 'Rules'}</Badge>{m.agents.map((a, k) => <button key={k} type="button" className="chip" onClick={() => go('atlas', { agent: a.agent })}>{a.agent} {a.name}</button>)}</div></div>)}{busy && <div className="msg" role="status">Agents are reading your records</div>}<div ref={end} /></div>
    <form className="row" onSubmit={e => { e.preventDefault(); ask(text) }}><input aria-label="Your question" value={text} maxLength={600} onChange={e => setText(e.target.value)} placeholder="Ask a question" /><Btn kind="primary" icon={Send} type="submit" busy={busy} disabled={!text.trim()}>Ask</Btn></form></Card>
    <Card title="Try these" sub="Questions your role can answer"><div className="list try">{(ASK[me.role] || ASK.default).map(s => <button key={s} type="button" disabled={busy} onClick={() => ask(s)}>{s}</button>)}</div><p className="foot">Gemini answers with the agents' read-only tools when it is available; otherwise the rules answer and say so.</p></Card></div></Page>
}
