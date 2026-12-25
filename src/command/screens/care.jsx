import React, { useEffect, useRef, useState } from 'react'
import { QRCodeSVG } from 'qrcode.react'
import { Activity, Camera, CheckCircle2, MapPin, ScanLine, Send, UserCheck, UserX, Users } from 'lucide-react'
import { ago, post, query, useApi, when } from '../api'
import { Act, Badge, Btn, Card, Dl, Empty, Field, Kpis, Load, Modal, Notice, PRESETS, Page, SearchBox, Select, Table, useApp } from '../ui'
import { AgentPanel } from './agents'

/* ---------------------------------------------------------------- patients and care plans */
export function Patients() {
  const { screen, me, params, go } = useApp(), plans = screen === 'care-plans'
  const [text, setText] = useState(''), [acuity, setAcuity] = useState(''), [old, setOld] = useState(false), [open, setOpen] = useState(null), [q0, setQ] = useState('')
  useEffect(() => { const t = setTimeout(() => setQ(text), 250); return () => clearTimeout(t) }, [text])
  // A link from Sarah or elsewhere (#/patients?patient=PAT000123) opens that patient's record.
  useEffect(() => { if (/^PAT\d{6}$/.test(params?.patient || '')) { setOpen(params.patient); setText(params.patient) } }, [params?.patient])
  const q = useApi(`/patients${query({ q: q0, acuity, discharged: old })}`)
  return <Page title={plans ? 'Care plans' : me.role === 'Nurse' ? 'My patients' : 'Patients'} sub={me.scope === 'own_patients' ? 'Only patients assigned to you' : me.scope === 'nursing' ? 'Every nurse’s patients, in every hospital' : me.hospital?.hospital_name}>
    <Card right={<><SearchBox value={text} onChange={setText} placeholder="Name, id or condition" /><Select aria-label="Acuity" value={acuity} onChange={setAcuity} options={[['', 'All acuity'], 'Critical', 'High', 'Moderate', 'Low']} /><label className="tick"><input type="checkbox" checked={old} onChange={e => setOld(e.target.checked)} />Include discharged</label></>}>
      <Load q={q}>{d => <Table rows={d.rows} onRow={r => setOpen(r.patient_id)} keyOf={r => r.patient_id} empty="No patient matches." cols={[
        { h: 'Patient', r: r => <><b>{r.name}</b><small>{r.patient_id} · {r.age} years</small></> }, { h: 'Acuity', r: r => <Badge value={r.acuity_level} /> }, { h: 'Condition', k: 'primary_condition' }, plans ? { h: 'Plan', r: r => r.care_plan_tier ? <>{r.care_plan_tier}<small>{r.episode}</small></> : 'None' } : { h: 'Status', k: 'discharge_status' }, { h: 'Nurse', k: 'nurse' }, { h: 'Home zone', k: 'zone' }, { h: 'Open risks', num: true, k: 'risks' }, { h: 'Open cases', num: true, k: 'cases' }]} />}</Load></Card>
    {open && <Patient id={open} onClose={() => { setOpen(null); q.reload(); if (params?.patient) go(screen) }} />}</Page>
}

function Patient({ id, onClose }) {
  const q = useApi(`/patients/${id}`), { me, startWorkflow } = useApp(), [agent, setAgent] = useState(null)
  const can = a => me.actions.includes(a)
  return <Modal wide title={q.data?.patient.name || id} sub={id} onClose={onClose}><Load q={q}>{d => { const e = d.episodes.find(x => x.status === 'Active'); return <div className="stack">
    <Dl items={[['Acuity', <Badge value={d.patient.acuity_level} />], ['Condition', d.patient.primary_condition], ['Status', d.patient.discharge_status], ['Nurse', d.nurse ? `${d.nurse.full_name} · ${d.nurse.shift}` : 'None'], ['Home zone', `${d.patient.zone} (synthetic)`], ['Care plan', e ? e.care_plan_tier : 'No active plan']]} />
    <div className="row wrap">{['H1', 'H5', 'H4', 'H6'].filter(a => me.agents.includes(a)).map(a => <Btn small key={a} onClick={() => setAgent(a)}>{{ H1: 'Review risk', H5: 'Next best action', H4: 'Check eligibility', H6: 'Match a nurse' }[a]}</Btn>)}{me.start.includes('EQUIPMENT_REQUEST') && <Btn small onClick={() => startWorkflow({ workflow: 'EQUIPMENT_REQUEST', patient_id: id })}>Request equipment</Btn>}</div>
    {agent && <AgentPanel key={agent} id={agent} preset={{ patient_id: id }} auto />}
    {e && can('care_plan_update') && <PlanForm e={e} tiers={d.tiers} reload={q.reload} />}
    <Card title="Sessions" tight><Table max={6} rows={d.sessions} cols={[{ h: 'When', r: r => when(r.scheduled_datetime_utc) }, { h: 'Mode', k: 'delivery_mode' }, { h: 'Status', r: r => <Badge value={r.session_status} /> }, { h: '', r: r => r.session_status === 'Scheduled' && can('visit_update') ? <span className="row"><Act small run={async () => { await post(`/sessions/${r.session_id}/status`, { status: 'Completed' }); q.reload() }} done="Session completed.">Done</Act><Act small kind="danger" run={async () => { await post(`/sessions/${r.session_id}/status`, { status: 'Missed' }); q.reload() }} done="Marked as missed.">Missed</Act></span> : r.session_status === 'Missed' && me.start.includes('MISSED_THERAPY') && Date.now() - new Date(r.scheduled_datetime_utc) < 6048e5 ? <Btn small onClick={() => startWorkflow({ workflow: 'MISSED_THERAPY', session_id: r.session_id })}>Recover</Btn> : null }]} /></Card>
    <div className="two"><Card title="Risks" tight><Table max={5} rows={d.risks} cols={[{ h: 'Risk', k: 'risk_type' }, { h: 'Severity', r: r => <Badge value={r.severity} /> }, { h: 'Status', r: r => <Badge value={r.status} /> }]} /></Card>
      <Card title="Devices" tight><Table max={5} rows={d.devices} cols={[{ h: 'Device', r: r => <>{r.device_type}<small>{r.device_id}</small></> }, { h: 'State', r: r => <Badge tone={r.ready ? 'teal' : 'red'}>{r.ready ? 'Ready' : r.blocks.filter(b => b !== 'in use by a patient').join('; ')}</Badge> }]} /></Card></div>
    <Card title="Follow-up cases" tight><Table max={5} rows={d.interventions} cols={[{ h: 'Case', r: r => <>{r.intervention_type || r.intervention_id}<small>{r.intervention_id}</small></> }, { h: 'Nurse', k: 'nurse' }, { h: 'Status', r: r => <Badge value={r.status} /> }, { h: '', r: r => can('visit_update') && ['Open', 'Assigned'].includes(r.status) && <Act small run={async () => { await post(`/interventions/${r.intervention_id}/status`, { status: 'Completed' }); q.reload() }} done="Case completed.">Complete</Act> }]} /></Card>
    <Card title="Supplies" tight><Table max={5} rows={d.supplies} cols={[{ h: 'Item', k: 'item_name' }, { h: 'Days left', num: true, k: 'days_remaining' }, { h: 'Risk', r: r => <Badge value={r.stockout_risk} /> }]} /></Card></div> }}</Load></Modal>
}
function PlanForm({ e, tiers, reload }) {
  const [tier, setTier] = useState(e.care_plan_tier), [hours, setHours] = useState('24'), [mode, setMode] = useState('Remote')
  return <Card title="Change the plan" tight><div className="row wrap end"><Field label="Support level"><Select value={tier} onChange={setTier} options={tiers.includes(tier) ? tiers : [tier, ...tiers]} /></Field><Act disabled={tier === e.care_plan_tier} run={async () => { await post(`/care-plans/${e.therapy_episode_id}`, { care_plan_tier: tier }); reload() }} done="Care plan updated.">Save level</Act>
    <Field label="Book a follow-up"><Select value={hours} onChange={setHours} options={[['4', 'In 4 hours'], ['24', 'In 24 hours'], ['72', 'In 3 days'], ['168', 'In 7 days']]} /></Field><Field label="How"><Select value={mode} onChange={setMode} options={['Remote', 'Home visit', 'In-person']} /></Field><Act run={async () => { await post(`/care-plans/${e.therapy_episode_id}`, { follow_up_hours: +hours, mode }); reload() }} done="Follow-up booked.">Book</Act></div></Card>
}

/* ---------------------------------------------------------------- visits and nurse match */
export const WeatherCell = ({ w }) => w ? <><Badge value={w.level}>{{ go: 'Go', caution: 'Caution', 'no-go': 'No-go' }[w.level]}</Badge><small>{w.reasons.join('; ')}</small></> : <small>No forecast</small>
const DECIDED = { keep: 'Keep', remote: 'Move to remote', defer: 'Moved by 24 hours' }

export function Visits() {
  const [preset, setPreset] = useState(''), q = useApi(`/visits${query({ preset })}`), [match, setMatch] = useState(null), { me, startWorkflow } = useApp()
  const decide = (r, d) => async () => { await post(`/visits/${r.session_id}/decision`, { decision: d, ...(preset && { preset }) }); q.reload() }
  return <Page title="Visits & nurse match" sub="Home visits in the next 72 hours, with weather at the visit time" right={<><Select aria-label="Weather source" value={preset} onChange={setPreset} options={PRESETS} />{me.start.includes('WEATHER_DISRUPTION') && <Btn onClick={() => startWorkflow({ workflow: 'WEATHER_DISRUPTION', preset })}>Plan a weather response</Btn>}</>}>
    <Load q={q}>{d => <>{d.weather_error && <Notice tone="amber">{d.weather_error} Visits are shown without weather advice.</Notice>}{preset && <Notice>Demonstration weather. Decisions record that a preset was used.</Notice>}
      <Card title="Visits" sub={`${d.rows.length} scheduled`}><Table rows={d.rows} keyOf={r => r.session_id} empty="No home visit is scheduled." cols={[{ h: 'Patient', r: r => <><b>{r.name}</b><small>{r.patient_id} · {r.zone} zone</small></> }, { h: 'When', r: r => when(r.at) }, { h: 'Acuity', r: r => <Badge value={r.acuity} /> }, { h: 'Nurse', k: 'nurse' }, { h: 'Weather', r: r => <WeatherCell w={r.weather} /> }, { h: 'Decision', r: r => r.decision ? <Badge tone="teal">{DECIDED[r.decision]}</Badge> : <span className="row"><Act small run={decide(r, 'keep')} done="Visit kept.">Keep</Act><Act small run={decide(r, 'remote')} done="Changed to a remote session.">Remote</Act><Act small run={decide(r, 'defer')} done="Moved by 24 hours.">Move 24 h</Act></span> }, { h: '', r: r => <Btn small icon={UserCheck} onClick={() => setMatch(r)}>Match</Btn> }]} /></Card></>}</Load>
    {match && <Match p={match} onClose={() => setMatch(null)} />}</Page>
}
function Match({ p, onClose }) {
  const q = useApi(`/nurse-match/${p.patient_id}`)
  return <Modal wide title={`Nurses for ${p.name}`} sub="Agent H6 ranks by specialty, availability and capacity" onClose={onClose}><Load q={q}>{d => <div className="stack"><Table rows={d.candidates} empty="No nurse meets every rule." cols={[{ h: '', r: r => d.candidates.indexOf(r) + 1 }, { h: 'Nurse', r: r => <><b>{r.nurse_name}</b><small>{r.nurse_id}{r.nurse_id === d.current ? ' · current nurse' : ''}</small></> }, { h: 'Specialty', r: r => r.specialty || d.specialty }, { h: 'Shift', k: 'shift' }, { h: 'Free capacity', num: true, r: r => r.remaining_capacity ?? r.available_capacity ?? '–' }]} />
    <Notice>Changing the nurse needs the Head Nurse. Start a missed-session recovery and choose another nurse to request it.</Notice>
    {d.excluded?.length > 0 && <details><summary>{d.excluded.length} nurses excluded</summary><ul className="plain">{d.excluded.slice(0, 12).map((x, i) => <li key={i}>{x.nurse_name || x.nurse_id}: {[].concat(x.reasons || x.reason || x.exclusion_reasons || []).join('; ')}</li>)}</ul></details>}</div>}</Load></Modal>
}

export function FieldPhone() {
  const [preset, setPreset] = useState(''), q = useApi(`/visits${query({ preset })}`), [nurse, setNurse] = useState('')
  const rows = q.data?.rows || [], nurses = [...new Map(rows.map(r => [r.nurse_id, r.nurse])).entries()], cur = nurse || nurses[0]?.[0], mine = rows.filter(r => r.nurse_id === cur)
  return <Page title="Field nurse phone" sub="What the visiting nurse sees on the road" right={<><Select aria-label="Nurse" value={cur || ''} onChange={setNurse} options={nurses} /><Select aria-label="Weather source" value={preset} onChange={setPreset} options={PRESETS} /></>}>
    <Load q={q}>{() => <div className="phone-row"><div className="phone"><header><b>Today’s route</b><span>{nurses.find(n => n[0] === cur)?.[1]}</span></header>{mine.length ? mine.map((r, i) => <article key={r.session_id}><div className="row between"><b>{i + 1}. {r.name}</b><Badge value={r.acuity} /></div><p><MapPin size={13} /> {r.zone} zone, {r.city}</p><p>{when(r.at)}</p><p><WeatherCell w={r.weather} /></p><div className="row"><Act small kind="primary" run={async () => { await post(`/sessions/${r.session_id}/status`, { status: 'Completed' }); q.reload() }} done="Visit completed.">Visit done</Act><Act small run={async () => { await post(`/sessions/${r.session_id}/status`, { status: 'Missed' }); q.reload() }} done="Marked as missed.">Not home</Act></div></article>) : <Empty>No visit is scheduled for this nurse.</Empty>}</div>
      <Card title="Notes"><ul className="plain"><li>Visits are in time order. The dataset has no street addresses, so there is no turn-by-turn route.</li><li>Zones are synthetic areas around the patient’s city.</li><li>“Not home” marks the session as missed, which makes it available for recovery on the coordination desk.</li></ul></Card></div>}</Load></Page>
}

/* ---------------------------------------------------------------- workforce and handover */
export function Workforce() {
  const [site, setSite] = useState(''), q = useApi(`/workforce${query({ hospital_id: site })}`), [sel, setSel] = useState(''), { me } = useApp(), [match, setMatch] = useState(null)
  return <Page title="Workforce" sub={me.scope === 'nursing' ? 'Every nurse you oversee: load, shift, recent sessions and assigned patients' : 'Load, shift and assigned patients'}><Load q={q}>{d => { const n = d.rows.find(x => x.nurse_id === sel) || d.rows[0], pts = d.patients.filter(p => p.assigned_nurse_id === n?.nurse_id), load = d.rows.reduce((a, r) => a + (r.current_patient_load || 0), 0), cap = d.rows.reduce((a, r) => a + (r.patient_assignment_capacity || 0), 0), none = d.patients.filter(p => !p.assigned_nurse_id).length, active = d.rows.filter(r => r.employment_status === 'Active').length; return <><Kpis icons={[UserX, Users, Activity]} items={[
    { label: 'Patients without a nurse', value: none, note: 'need cover', tone: none ? 'red' : 'teal' },
    { label: 'Nurse availability', value: `${active}/${d.rows.length}`, note: 'active on the roster', tone: 'blue' },
    { label: 'Staffing utilisation', value: cap ? `${Math.round(load / cap * 100)}%` : '–', note: `${load} patients against capacity ${cap}`, tone: cap && load / cap > .9 ? 'amber' : 'teal' },
  ]} /><div className="split"><Card title="Nurses" sub={`${d.rows.length} at ${d.scope || me.hospital.hospital_name}`} right={d.hospitals?.length > 0 && <Select aria-label="Hospital" value={site} onChange={v => { setSite(v); setSel('') }} options={[['', 'All hospitals'], ...d.hospitals.map(h => [h.hospital_id, h.hospital_name])]} />}><Table rows={d.rows} onRow={r => setSel(r.nurse_id)} keyOf={r => r.nurse_id} cols={[{ h: 'Nurse', r: r => <><b>{r.full_name}</b><small>{r.nurse_id} · {r.specialty}{d.hospitals?.length ? ` · ${r.hospital_name}` : ''}</small></> }, { h: 'Shift', k: 'shift' }, { h: 'Sessions, 30 days', r: r => <>{r.done_30d} done<small className={r.missed_30d ? 'bad' : ''}>{r.missed_30d} missed</small></> }, { h: 'Status', r: r => <Badge tone={r.employment_status === 'Active' ? 'teal' : 'amber'}>{r.employment_status}</Badge> }, { h: 'Load', r: r => <span className="prog"><i style={{ width: `${Math.min(100, r.current_patient_load / r.patient_assignment_capacity * 100)}%`, background: r.current_patient_load >= r.patient_assignment_capacity ? 'var(--red)' : undefined }} /><b>{r.current_patient_load}/{r.patient_assignment_capacity}</b></span> }]} /></Card>
    <Card title={n?.full_name} sub={`${pts.length} patients${n?.hospital_name ? ` at ${n.hospital_name}` : ''}`}><Table max={14} rows={pts} keyOf={r => r.patient_id} cols={[{ h: 'Patient', r: r => <><b>{r.name}</b><small>{r.patient_id}</small></> }, { h: 'Acuity', r: r => <Badge value={r.acuity_level} /> }, { h: '', r: r => <Btn small onClick={() => setMatch(r)}>Match a nurse</Btn> }]} /><p className="foot">Loads are the recorded workload, which can include patients at other sites.</p></Card></div></> }}</Load>{match && <Match p={match} onClose={() => setMatch(null)} />}</Page>
}

export function Handover() {
  const q = useApi('/handover'), { go } = useApp(), [body, setBody] = useState(''), [pid, setPid] = useState('')
  return <Page title="Handover" sub="Priorities, open decisions and notes for the next shift"><Load q={q}>{d => <><div className="split"><Card title="Patients first" sub="Acuity, open risks and device readiness"><Table rows={d.patients} keyOf={r => r.patient_id} cols={[{ h: 'Patient', r: r => <><b>{r.name}</b><small>{r.patient_id} · {r.condition}</small></> }, { h: 'Acuity', r: r => <Badge value={r.acuity} /> }, { h: 'Open risks', num: true, k: 'risks' }, { h: 'Device', r: r => r.device ? <Badge tone={r.device.ready ? 'teal' : 'red'}>{r.device.device_type}{r.device.ready ? '' : ': not ready'}</Badge> : 'None' }, { h: 'Next session', r: r => when(r.next_at) }]} /></Card>
    <div className="stack"><Card title="Write a note"><Field label="About"><Select value={pid} onChange={setPid} options={[['', 'The whole unit'], ...d.patients.map(p => [p.patient_id, `${p.name} · ${p.patient_id}`])]} /></Field><Field label="Note"><textarea rows={3} maxLength={1000} value={body} onChange={e => setBody(e.target.value)} /></Field><Act kind="primary" icon={Send} disabled={body.trim().length < 3} run={async () => { await post('/handover', { body, ...(pid && { patient_id: pid }) }); setBody(''); q.reload() }} done="Note added.">Add note</Act></Card>
      <Card title="Open decisions">{d.decisions.length ? <div className="list">{d.decisions.map(x => <button key={x.run_id + x.title} type="button" onClick={() => go('workflows', { run: x.run_id })}><b>{x.title}</b><small>{x.run_title}</small></button>)}</div> : <Empty>None open.</Empty>}</Card></div></div>
    <Card title="Notes">{d.notes.length ? <ul className="notes">{d.notes.map(n => <li key={n.note_id}><div><b>{n.patient_id || 'Unit note'}</b><p>{n.body}</p><small>{n.author} · {ago(n.created_at)}</small></div>{n.acknowledged_at ? <Badge tone="teal">Read by {n.acknowledged_by}</Badge> : <Act small icon={CheckCircle2} run={async () => { await post(`/handover/${n.note_id}/acknowledge`); q.reload() }} done="Acknowledged.">Acknowledge</Act>}</li>)}</ul> : <Empty>No notes yet.</Empty>}</Card>
    <Card title="Last 12 hours"><Table rows={d.events} keyOf={r => r.run_id} onRow={r => go('workflows', { run: r.run_id })} empty="No workflow changed in the last 12 hours." cols={[{ h: 'Workflow', k: 'title' }, { h: 'Status', r: r => <Badge value={r.status} /> }, { h: 'Changed', r: r => ago(r.updated_at) }]} /></Card></>}</Load></Page>
}

/* ---------------------------------------------------------------- AR bedside */
export function Bedside() {
  const q = useApi('/devices'), { startWorkflow, me } = useApp(), video = useRef(null)
  const [id, setId] = useState(''), [found, setFound] = useState(null), [cam, setCam] = useState(null), [msg, setMsg] = useState(''), stream = useRef(null)
  const rows = q.data?.rows.filter(r => me.role !== 'Nurse' || r.mine) || [], all = q.data?.rows || [], dev = all.find(r => r.device_id === found)
  const lookup = code => { const m = String(code).toUpperCase().match(/DEV\d{6}/)?.[0]; if (all.some(r => r.device_id === m)) { setFound(m); setMsg('') } else { setFound(null); setMsg(m ? `${m} is not at your hospital.` : 'No device code was read.') } }
  const stop = () => { stream.current?.getTracks().forEach(t => t.stop()); stream.current = null; setCam(null) }
  useEffect(() => stop, [])
  useEffect(() => {
    if (cam !== 'on' || !video.current) return
    video.current.srcObject = stream.current
    if (!('BarcodeDetector' in window)) { setMsg('This browser cannot read codes from the camera. Enter the code instead.'); return }
    const det = new window.BarcodeDetector({ formats: ['qr_code'] }); let on = true
    const t = setInterval(async () => { try { const r = await det.detect(video.current); if (on && r[0]) { lookup(r[0].rawValue); stop() } } catch { /* frame not ready */ } }, 400)
    return () => { on = false; clearInterval(t) }
  }, [cam])
  const camera = async () => { try { stream.current = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment' } }); setCam('on'); setMsg('') } catch { setMsg('The camera is not available or permission was refused. Choose or type a device instead.') } }
  const cur = id || rows[0]?.device_id
  return <Page title="AR bedside" sub="Scan a device to see its live record over the picture"><Load q={q}>{d => <div className="phone-row"><div className="phone ar"><div className="view">{cam ? <video ref={video} autoPlay playsInline muted /> : <div className="frame"><ScanLine size={42} />{dev ? <span>{dev.device_type}</span> : <span>Nothing scanned</span>}</div>}
    {dev && <div className={`hud ${dev.ready ? 'ok' : 'bad'}`}><b>{dev.device_type} {dev.device_id}</b><span>{dev.zone_label} · {dev.manufacturer} {dev.model}</span><span>{dev.ready ? 'Ready for use' : dev.blocks.filter(b => b !== 'in use by a patient').join('; ')}</span><span>Battery {dev.battery_percent}% · health {dev.health_score} · {dev.open_alarms} open alarms</span>{dev.patient_id && <span>Patient {dev.patient_id}</span>}</div>}</div>
    <div className="row">{cam ? <Btn onClick={stop}>Stop camera</Btn> : <Btn icon={Camera} onClick={camera}>Use camera</Btn>}{dev && me.start.includes('DEVICE_FAILURE') && <Btn kind="danger" onClick={() => startWorkflow({ workflow: 'DEVICE_FAILURE', device_id: dev.device_id })}>Report fault</Btn>}</div></div>
    <Card title="Find a device" sub={me.role === 'Nurse' ? 'Devices with your patients are listed; any device at your hospital can be scanned' : 'Devices at your hospital'}><Field label="Device"><Select value={cur || ''} onChange={setId} options={rows.map(r => [r.device_id, `${r.device_type} ${r.device_id} · ${r.zone_label}`])} /></Field><div className="row"><Btn kind="primary" icon={ScanLine} disabled={!cur} onClick={() => lookup(cur)}>Scan this device</Btn></div>
      <Field label="Or enter a code"><input placeholder="DEV000000" onKeyDown={e => e.key === 'Enter' && lookup(e.target.value)} /></Field>{msg && <Notice tone="amber">{msg}</Notice>}{cur && <div className="qr"><QRCodeSVG value={cur} size={120} /><small>Test label for {cur}. Scan it with a second device.</small></div>}<p className="foot">Readings are the last recorded telemetry, {when(d.telemetry_as_of)}. This is a camera overlay, not a certified medical display.</p></Card></div>}</Load></Page>
}
