import React, { useState } from 'react'
import { ShieldOff, Wrench } from 'lucide-react'
import { mins, post, useApi, when } from '../api'
import { Act, Badge, Bars, Btn, Card, Dl, Empty, Field, Load, Modal, Notice, Page, Ring, SearchBox, Select, Table, Tabs, useApp } from '../ui'
import { AgentPanel } from './agents'

/* ---------------------------------------------------------------- one device */
export function DeviceDrawer({ id, data, onClose, reload }) {
  const { me, startWorkflow } = useApp(), d = data.rows.find(x => x.device_id === id), [zone, setZone] = useState('PORTER'), [agent, setAgent] = useState(null)
  const zones = [['PORTER', 'Porter hub'], ['WORKSHOP', 'Biomedical workshop'], ['QUARANTINE', 'Quarantine cage'], ...Object.keys(data.units).map(u => [`${u}:store`, `${u} store`])]
  if (!d) return null
  return <Modal wide title={`${d.device_type} ${d.device_id}`} sub={`${d.manufacturer} ${d.model} · ${d.serial_number}`} onClose={onClose}><div className="stack">
    <Dl items={[['Where', d.zone_label], ['State', <Badge tone={d.ready ? 'teal' : 'red'}>{d.ready ? 'Ready' : 'Not ready'}</Badge>], ['Recorded status', d.operational_status], ['Health', d.health_score], ['Battery', `${d.battery_percent}%`], ['Temperature', `${d.temperature_c} °C`], ['Maintenance due', d.next_maintenance_due], ['Last reading', when(d.telemetry_timestamp_utc)], ['Open alarms', d.open_alarms], ['Failure risk', `${d.risk} of 100`], d.patient_id ? ['Patient', d.patient_id] : d.with_patient && ['Patient', 'In use'], d.open_ticket_id && ['Ticket', d.open_ticket_id]]} />
    {d.blocks.length > 0 && <Notice tone="amber">{d.blocks.join('; ')}</Notice>}
    <div className="row wrap">{me.start.includes('DEVICE_FAILURE') && (me.role !== 'Nurse' || d.mine) && <Btn kind="danger" onClick={() => startWorkflow({ workflow: 'DEVICE_FAILURE', device_id: id })}>Report fault</Btn>}{d.recall_case_id && me.start.includes('DEVICE_RECALL') && <Btn kind="danger" onClick={() => startWorkflow({ workflow: 'DEVICE_RECALL', recall_case_id: d.recall_case_id })}>Respond to recall</Btn>}
      {me.actions.includes('work_order_create') && !d.open_ticket_id && !d.with_patient && <Act icon={Wrench} run={async () => { await post('/tickets', { device_id: id }); reload(); onClose() }} done="Maintenance order raised.">Book maintenance</Act>}
      {['M1', 'M2', 'M4', 'M5'].filter(a => me.agents.includes(a)).map(a => <Btn key={a} small onClick={() => setAgent(a)}>{{ M1: 'Identify', M2: 'Check condition', M4: 'Explain risk', M5: 'Service options' }[a]}</Btn>)}</div>
    {me.actions.includes('preposition') && !d.with_patient && <div className="row end"><Field label="Move to"><Select value={zone} onChange={setZone} options={zones} /></Field><Act run={async () => { const r = await post(`/devices/${id}/move`, { zone }); reload(); return r }} done={r => `Moved to ${r.label}, about ${r.metres} m.`}>Record move</Act></div>}
    {agent && <AgentPanel key={agent} id={agent} preset={{ device_id: id }} auto />}</div></Modal>
}

/* ---------------------------------------------------------------- tracker: building section */
export function Tracker() {
  const q = useApi('/devices', { poll: 20000 }), [open, setOpen] = useState(null), [text, setText] = useState(''), [type, setType] = useState('')
  return <Page title="Device tracker" sub="Where each device is, by floor" right={<SearchBox value={text} onChange={setText} placeholder="Find a device" />}><Load q={q}>{d => {
    const hit = x => (!text || `${x.device_id} ${x.device_type} ${x.manufacturer}`.toLowerCase().includes(text.toLowerCase())) && (!type || x.device_type === type), floors = [4, 3, 2, 1]
    const zones = f => [...Object.entries(d.units).filter(([, x]) => x === f).flatMap(([u]) => [`${u}:bed`, `${u}:store`]), ...(f === 1 ? ['PORTER'] : [])], under = ['WORKSHOP', 'QUARANTINE']
    const Zone = z => { const ds = d.rows.filter(x => x.zone === z); return <div key={z} className={`zone ${z === 'QUARANTINE' ? 'q' : ''}`}><h4>{{ PORTER: 'Porter hub', WORKSHOP: 'Workshop', QUARANTINE: 'Quarantine' }[z] || z.replace(':bed', ' bedside').replace(':store', ' store')}</h4><div>{ds.map(x => <button key={x.device_id} type="button" className={`pin ${x.recall_case_id ? 'recall' : x.ready ? 'ok' : 'bad'} ${hit(x) ? '' : 'dim'} ${x.mine ? 'mine' : ''}`} onClick={() => setOpen(x.device_id)} title={`${x.device_type} ${x.device_id}`}>{short(x.device_type)}</button>)}{!ds.length && <small>Empty</small>}</div></div> }
    return <><Card right={<><Select aria-label="Type" value={type} onChange={setType} options={[['', 'All types'], ...new Set(d.rows.map(x => x.device_type))]} /><span className="key"><i className="ok" />Ready<i className="bad" />Not ready<i className="recall" />Recalled</span></>} title={d.hospital.hospital_name} sub={`${d.rows.length} devices · telemetry as of ${when(d.telemetry_as_of)}`}>
      <div className="building">{floors.map(f => <div key={f} className="floor"><span>Floor {f}</span><div>{zones(f).map(Zone)}</div></div>)}<div className="floor base"><span>Lower level</span><div>{under.map(Zone)}</div></div></div><p className="foot">Positions come from recorded units and moves. No live positioning system is connected.</p></Card>
      <Card title="Alerts" sub={`${d.alerts.length} found`}>{d.alerts.length ? <ul className="needs">{d.alerts.slice(0, 12).map((a, i) => <li key={i}><i className={`bar t-${a.severity === 'Medium' ? 'amber' : 'red'}`} /><div><b>{a.text}</b><span>{a.severity}</span></div><Btn small onClick={() => setOpen(a.device_id)}>Open</Btn></li>)}</ul> : <Empty>No position alerts.</Empty>}</Card>
      {open && <DeviceDrawer id={open} data={d} onClose={() => setOpen(null)} reload={q.reload} />}</> }}</Load></Page>
}
export const short = t => ({ 'Infusion Pump': 'PUMP', 'Patient Monitor': 'MON', Ventilator: 'VENT', Defibrillator: 'DEFIB', Ultrasound: 'US', 'MRI Scanner': 'MRI', 'CT Scanner': 'CT', 'Portable X-Ray': 'X-RAY', 'Anesthesia Machine': 'ANES' }[t] || t.slice(0, 5).toUpperCase())

/* ---------------------------------------------------------------- work orders */
const STAGES = ['Proposed', 'Open', 'Scheduled', 'In progress', 'Evidence', 'Closed']
export function WorkOrders() {
  const q = useApi('/work-orders', { poll: 12000 }), [open, setOpen] = useState(null), cur = q.data?.rows.find(t => t.ticket_id === open)
  return <Page title="Work orders" sub="From proposal to verified closure"><Load q={q}>{d => <><div className="kanban six">{STAGES.map(s => { const r = d.rows.filter(t => t.stage === s); return <section key={s}><h3>{s === 'Evidence' ? 'Ready to verify' : s}<em>{r.length}</em></h3>{r.slice(0, 15).map(t => <button key={t.ticket_id} type="button" className="kcard" onClick={() => setOpen(t.ticket_id)}><b>{t.device_type}</b><span>{t.alarm_type || 'Service'} · {t.device_id}</span><span>{t.hospital_name}</span><small className="row">{t.recall_case_id && <Badge tone="red">Recall</Badge>}{s !== 'Closed' && <Badge value={t.sla_state}>{mins(t.minutes_left)}</Badge>}</small></button>)}{!r.length && <p className="mute">None</p>}</section> })}</div>{cur && <Ticket t={cur} items={d.evidence_items} reload={q.reload} onClose={() => setOpen(null)} />}</>}</Load></Page>
}
function Ticket({ t, items, reload, onClose }) {
  const { me } = useApp(), can = a => me.actions.includes(a), [note, setNote] = useState(''), [tech, setTech] = useState('')
  const sched = can('work_order_schedule') && ['Open', 'Scheduled'].includes(t.stage), tq = useApi(sched ? `/tickets/${t.ticket_id}/technicians` : null)
  const go = (path, body) => async () => { const r = await post(`/tickets/${t.ticket_id}/${path}`, body); await reload(); return r }
  const pick = tech || tq.data?.rows[0]?.technician_id
  return <Modal wide title={t.ticket_id} sub={`${t.device_type} ${t.device_id} · ${t.hospital_name}`} onClose={onClose}><div className="stack">
    <Dl items={[['Stage', <Badge value={t.stage} />], ['Fault', t.alarm_type || 'Not recorded'], ['Priority', t.priority], ['Service time left', <Badge value={t.sla_state}>{t.stage === 'Closed' ? 'Closed' : mins(t.minutes_left)}</Badge>], ['Technician', t.technician_name ? `${t.technician_name} · ${t.specialization}` : 'None'], ['Opened', when(t.ticket_created_utc)], ['Work order', t.work_order_id], t.recall_case_id && ['Recall', t.recall_case_id]]} />
    {t.stage === 'Proposed' && (can('work_order_verify') ? <Act kind="primary" run={go('accept')} done="Accepted. The vendor can schedule it.">Accept work order</Act> : <Notice>Waiting for the hospital biomedical manager to accept it.</Notice>)}
    {sched && <Load q={tq}>{d => d.rows.length ? <div className="row end"><Field label="Technician" hint="Free technicians with a suitable specialism, nearest first"><Select value={pick} onChange={setTech} options={d.rows.map(r => [r.technician_id, `${r.name} · ${r.specialization} · workload ${r.workload}${r.km != null ? ` · ${r.km} km` : ''}`])} /></Field><Act kind="primary" run={go('schedule', { technician_id: pick })} done="Technician scheduled.">{t.stage === 'Open' ? 'Schedule' : 'Change technician'}</Act></div> : <Empty>No suitable technician is free.</Empty>}</Load>}
    {t.stage === 'Scheduled' && can('work_order_progress') && <Act run={go('begin')} done="Work started.">Technician is on site</Act>}
    {['In progress', 'Evidence', 'Closed'].includes(t.stage) && <Card title="Evidence" tight sub="All four are needed before closure"><ul className="needs">{Object.entries(items).map(([k, l]) => <li key={k}><i className={`bar t-${t.evidence[k] ? 'teal' : 'grey'}`} /><div><b>{l}</b><span>{t.evidence[k] ? `Recorded by ${t.evidence[k]}` : 'Not recorded'}</span></div>{!t.evidence[k] && can('work_order_progress') && <Act small run={async () => { await go('evidence', { item: k, note })(); setNote('') }} done={`${l}: recorded.`}>Record</Act>}</li>)}</ul>{t.stage === 'In progress' && can('work_order_progress') && <Field label="Note for the next evidence item, optional"><input maxLength={300} value={note} onChange={e => setNote(e.target.value)} /></Field>}</Card>}
    {t.stage === 'Evidence' && (can('work_order_verify') ? <Act kind="primary" run={go('close')} done={r => `Closed. Device: ${r.device_status}.`}>Verify and close</Act> : <Notice>Waiting for the hospital biomedical manager to verify it.</Notice>)}</div></Modal>
}

/* ---------------------------------------------------------------- gap radars */
export const CareGaps = () => <Gaps domain="care" title="Care gap radar" sub="Agents scan live care records for probable gaps and propose fixes; a person approves every change." />
export const DeviceGaps = () => <Gaps domain="device" title="Device gap radar" sub="Agents scan live equipment, service and supply records for probable gaps; a person approves every change." />
// Closer to the centre means more severe; clear gap types sit on the rim.
const SEV = { Critical: .22, High: .4, Medium: .6, Low: .78 }, HUE = { Critical: 'var(--c-red)', High: 'var(--c-red)', Medium: 'var(--c-amber)', Low: 'var(--c-blue)' }
const hue = g => g.count ? HUE[g.severity] || 'var(--c-blue)' : 'var(--c-teal)'

function Gaps({ domain, title, sub }) {
  const q = useApi(`/gaps/${domain}`, { poll: 20000 }), { me, go, startWorkflow } = useApp(), [sel, setSel] = useState(null), [tab, setTab] = useState('open')
  const setLevel = async (code, level) => { try { await post(`/gaps/${code}/level`, { level }) } finally { q.reload() } }
  return <Page title={title} sub={sub}><Load q={q}>{d => {
    const rows = d.rows.filter(g => tab === 'all' || (tab === 'open' ? g.count : !g.count)), g = d.rows.find(x => x.code === sel) || d.rows.find(x => x.count) || d.rows[0]
    const open = d.rows.filter(x => x.count), serious = open.filter(x => ['Critical', 'High'].includes(x.severity)), running = d.rows.reduce((n, x) => n + x.evidence.filter(e => e.run_id).length, 0), oneTap = d.rows.filter(x => x.level === 'one_tap').length
    const start = (g, e, fast) => startWorkflow({ workflow: g.start.workflow, [g.start.field]: e.id }, fast)
    return <>
      <section className="radar-hero" aria-label="Radar and readiness">
        <Radar rows={d.rows} sel={g.code} onSel={setSel} />
        <div>
          <div className="ring-row"><Ring value={d.readiness} label="readiness" size={112} /><div><h2>{domain === 'care' ? 'Care' : 'Device'} readiness index</h2><p>{open.length} open gap type{open.length === 1 ? '' : 's'}. Closer to the centre means more severe; teal dots on the rim are clear.</p></div></div>
          <div className="stat-tiles"><div><b>{open.length}</b><span>open gap types</span></div><div><b>{serious.length}</b><span>critical or high</span></div><div><b>{running}</b><span>fixes in a workflow</span></div><div><b>{d.rows.length - open.length}</b><span>clear</span></div></div>
          <p className="mute">Readiness is 100 minus a fixed penalty per open gap type. Each gap comes from a rule over live records; starting a fix opens a workflow.</p>
        </div>
      </section>
      <Card title="Autopilot levels" sub="How far each gap type may go on its own. No level lets an agent change a record without a person.">
        <div className="row wrap">{d.can_set ? <Act icon={ShieldOff} kind="danger" run={async () => { await post('/gaps/all/level', { level: 'suggest' }); q.reload() }} done="Every gap is back to suggest only.">Stop all one-tap starts</Act> : <p className="mute">Your role can view levels but not change them.</p>}<small>{oneTap} gap type{oneTap === 1 ? '' : 's'} on one tap</small></div>
        <Table rows={d.rows} keyOf={r => r.code} cols={[{ h: 'Gap', r: r => <><b>{r.title}</b><small>{r.axis} · {r.count ? `${r.count} found` : 'clear'}</small></> },
          { h: 'Level', r: r => d.can_set && (r.start || r.level === 'one_tap') ? <select aria-label={`Level for ${r.title}`} value={r.level} onChange={e => setLevel(r.code, e.target.value)}><option value="suggest">Suggest only</option><option value="one_tap">One-tap start</option></select> : <span className="tag">{r.start ? (r.level === 'one_tap' ? 'One-tap start' : 'Suggest only') : 'View only'}</span> },
          { h: 'Guardrail', r: r => <span className="mute">{r.start ? `Starts ${r.start.workflow.replaceAll('_', ' ').toLowerCase()}; ${r.owner_label} still approves each change` : 'No workflow to start; open the related screen'}</span> }]} />
        <p className="foot">Suggest: you review the request, then start it. One-tap: the request starts at once, and human approvals still apply.</p>
      </Card>
      <div className="split rev">
        <div className="stack"><Tabs value={tab} onChange={setTab} items={[['open', 'Open', open.length], ['clear', 'Clear', d.rows.length - open.length], ['all', 'All', d.rows.length]]} />
          <div className="list gap-list">{rows.map(x => <button key={x.code} type="button" className={x.code === g.code ? 'on' : ''} onClick={() => setSel(x.code)}><i className="sev-dot" style={{ color: hue(x) }} /><div><b>{x.title}</b><small style={{ color: hue(x) }}>{x.axis} · {x.count ? x.severity : 'Clear'}</small><small>{x.count ? `${x.count} found · ${x.owner_label}` : 'None found'}</small></div><span className="tag">{x.count ? `Open · ${x.count}` : 'Clear'}</span></button>)}{!rows.length && <Empty>No gap types here.</Empty>}</div></div>
        <Card title={<span className="row"><i className="sev-dot" style={{ color: hue(g) }} />{g.title}</span>} sub={`${g.axis} · ${g.count ? g.severity : 'Clear'} · owner: ${g.owner_label}`} right={<Badge value={g.count ? g.severity : 'Clear'} />}>
          <dl className="gate"><dt>Agents</dt><dd>{g.agents.map(a => <span key={a} className="agent-chip">{a}</span>)}</dd><dt>Human gate</dt><dd>{g.owner_label} approves each change</dd>
            {d.can_set && (g.start || g.level === 'one_tap') && <><dt>Level</dt><dd><Tabs label="Level" value={g.level} onChange={v => setLevel(g.code, v)} items={[['suggest', 'Suggest'], ['one_tap', 'One tap']]} /></dd></>}</dl>
          {g.evidence.length ? <ul className="needs">{g.evidence.map(e => <li key={e.id}><i className={`bar t-${g.severity === 'Medium' ? 'amber' : g.severity === 'Low' ? 'blue' : 'red'}`} /><div><b>{e.label}</b></div>{e.run_id ? <Btn small onClick={() => go('workflows', { run: e.run_id })}>Open workflow</Btn> : g.can_start ? <Btn small kind="primary" onClick={() => start(g, e, g.level === 'one_tap')}>{g.level === 'one_tap' ? 'Start now' : 'Review'}</Btn> : null}</li>)}</ul> : <p className="mono-note">{g.count ? 'Details are limited to the care team.' : 'No record matches this rule.'}</p>}
          {g.count > g.evidence.length && g.evidence.length > 0 && <p className="foot">Showing {g.evidence.length} of {g.count}.</p>}{!g.can_start && g.screen !== `${domain}-gaps` && me.screens.includes(g.screen) && <Btn onClick={() => go(g.screen)}>Open the related screen</Btn>}</Card></div></> }}</Load></Page>
}
function Radar({ rows, sel, onSel }) {
  const n = rows.length, C = [200, 175], R = 130, pt = (i, r) => { const a = i / n * 2 * Math.PI - Math.PI / 2; return [C[0] + Math.cos(a) * r, C[1] + Math.sin(a) * r] }
  const arc = (deg) => { const a = deg * Math.PI / 180 - Math.PI / 2; return `${C[0] + Math.cos(a) * R} ${C[1] + Math.sin(a) * R}` }
  return <svg className="radar" viewBox="0 0 400 350" role="group" aria-label="Gap radar">
    <defs><linearGradient id="cc-sweep" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stopColor="#22d3ee" stopOpacity="0" /><stop offset="1" stopColor="#22d3ee" stopOpacity=".32" /></linearGradient></defs>
    <circle className="disk" cx={C[0]} cy={C[1]} r={R} />{[.25, .5, .75].map(r => <circle key={r} className="rg" cx={C[0]} cy={C[1]} r={r * R} />)}
    <g className="sweep" aria-hidden="true"><path d={`M${C[0]} ${C[1]} L${arc(0)} A${R} ${R} 0 0 1 ${arc(38)} Z`} fill="url(#cc-sweep)" /></g>
    {rows.map((g, i) => { const [x, y] = pt(i, R), [a, b] = pt(i, (g.count ? SEV[g.severity] || .6 : 1) * R), [t, u] = pt(i, R + 18)
      return <g key={g.code} className={`gap ${g.code === sel ? 'on' : ''}`} tabIndex={0} role="button" aria-label={`${g.title}: ${g.count ? `${g.severity}, ${g.count} found` : 'clear'}`} onClick={() => onSel(g.code)} onKeyDown={e => e.key === 'Enter' && onSel(g.code)}>
        <line x1={C[0]} y1={C[1]} x2={x} y2={y} /><circle className="dot" cx={a} cy={b} r={g.code === sel ? 8 : 6} style={{ fill: hue(g), color: hue(g) }} /><text x={t} y={u + 3} textAnchor={Math.abs(t - C[0]) < 20 ? 'middle' : t > C[0] ? 'start' : 'end'}>{g.axis}{g.count ? ` ${g.count}` : ''}</text></g> })}
    <circle className="hub" cx={C[0]} cy={C[1]} r="4" /></svg>
}

/* ---------------------------------------------------------------- forecast */
export function Forecast() {
  const q = useApi('/forecast'), { me } = useApp(), [open, setOpen] = useState(null), devs = useApi(open ? '/devices' : null)
  return <Page title="Forecast" sub="Demand, maintenance and stock over the coming weeks"><Load q={q}>{d => { const m = Math.max(1, ...d.weeks.map(w => w.value)); return <><Notice>{d.basis}</Notice><div className="grid3"><Card title="Equipment demand, next 24 hours" sub="Expected requests against ready spares"><Table rows={d.demand} cols={[{ h: 'Type', k: 'type' }, { h: 'Expected', num: true, k: 'need' }, { h: 'Spare', num: true, k: 'spare' }, { h: '', r: r => <Badge tone={r.spare < r.need ? 'red' : 'teal'}>{r.spare < r.need ? 'Short' : 'Covered'}</Badge> }]} /></Card><Card title="Maintenance by week" sub={`${d.overdue} already overdue`}><Bars max={m} bars={d.weeks.map(w => ({ ...w, text: String(w.value), tone: 'blue' }))} /></Card>
    {d.stock.length > 0 && <Card title="Stock days left" sub="Lowest first"><Table rows={d.stock} cols={[{ h: 'Item', r: r => <>{r.item_name}<small>{r.name}</small></> }, { h: 'Days', num: true, k: 'days' }]} /></Card>}</div>
    <Card title="Due within 60 days or overdue"><Table rows={d.due} max={15} keyOf={r => r.device_id} onRow={me.screens.includes('tracker') ? r => setOpen(r.device_id) : undefined} cols={[{ h: 'Device', r: r => <><b>{r.device_type}</b><small>{r.device_id}</small></> }, { h: 'Hospital', k: 'hospital_name' }, { h: 'Due', r: r => <>{r.next_maintenance_due}{new Date(r.next_maintenance_due) < Date.now() && <Badge tone="red">Overdue</Badge>}</> }, { h: 'Risk', num: true, k: 'risk' }, { h: 'Why', r: r => r.risk_why.join('; ') }]} /></Card>{open && devs.data && <DeviceDrawer id={open} data={devs.data} onClose={() => setOpen(null)} reload={q.reload} />}</> }}</Load></Page>
}
