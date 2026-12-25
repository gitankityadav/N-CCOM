import React, { useState } from 'react'
import { Activity, AlertTriangle, BedDouble, Boxes, Building2, CalendarClock, CheckCircle2, ClipboardList, Cpu, HeartPulse, PackageX, Play, ShieldAlert, Truck, Users, Wrench } from 'lucide-react'
import { num, post, useApi, when } from '../api'
import { Act, Badge, Btn, Card, Charts, Kpis, Load, Needs, Page, SearchBox, Table, Tabs, useApp } from '../ui'
import { DeviceDrawer } from './devices'
import { FLOW } from './workflows'

const ICONS = {
  coordination: [Users, HeartPulse, AlertTriangle, CalendarClock], 'my-shift': [BedDouble, CalendarClock, Cpu, ClipboardList], network: [Building2, ClipboardList, ShieldAlert, Activity], 'asset-health': [Cpu, AlertTriangle, Wrench, Activity],
  service: [ShieldAlert, Wrench, CalendarClock, CheckCircle2], supply: [PackageX, Truck, Boxes, ClipboardList], 'command-center': [BedDouble, Users, Cpu, ClipboardList],
}
const TITLE = {
  coordination: ['Coordination desk', 'Therapy, visits and recovery plans for your hospital'], 'my-shift': ['My shift', 'Your patients, sessions and devices'], network: ['Network command', 'All hospitals, decisions and risks'],
  'asset-health': ['Asset health', 'Readiness of every device at your hospital'], service: ['Service & lifecycle', 'Recalls, firmware and service across the installed base'], supply: ['Supply & stock', 'Hubs, stock cover and live deliveries'], 'command-center': ['Command centre', 'Every nurse, their patients and the equipment, across all hospitals'],
}

/** One dashboard frame; the content, scope and lower section differ by persona. */
export function Home() {
  const { me, screen, startWorkflow } = useApp(), q = useApi('/home', { poll: 15000 }), [t, s] = TITLE[screen]
  const Extra = { 'asset-health': Assets, service: Recalls, supply: Stock, coordination: Sessions, 'my-shift': Sessions, network: Hospitals, 'command-center': Quick }[screen]
  return <Page title={t} sub={s} right={me.start.slice(0, 2).map((w, i) => <Btn key={w} kind={i ? '' : 'primary'} icon={Play} onClick={() => startWorkflow({ workflow: w })}>{FLOW[w][0]}</Btn>)}>
    <Load q={q}>{d => <><Kpis items={d.kpis} icons={ICONS[screen]} /><Charts items={d.charts} /><Needs items={d.needs} />{Extra && <Extra home={d} reload={q.reload} />}</>}</Load></Page>
}

function Sessions({ home, reload }) {
  const { me } = useApp(), nurse = me.role === 'Nurse'
  const q = useApi(nurse ? null : '/visits')
  const rows = nurse ? home.sessions : q.data?.rows
  if (!nurse && !q.data) return <Load q={q}>{() => null}</Load>
  return <Card title={nurse ? 'My sessions, next 48 hours' : 'Upcoming home visits'} sub="Mark each session as done or missed"><Table rows={rows} max={10} keyOf={r => r.session_id} empty="No session is due." cols={[
    { h: 'Patient', r: r => <><b>{r.name}</b><small>{r.patient_id}</small></> }, { h: 'When', r: r => when(r.scheduled_datetime_utc || r.at) }, nurse ? { h: 'Mode', k: 'delivery_mode' } : { h: 'Nurse', k: 'nurse' },
    { h: '', r: r => <span className="row"><Act small run={async () => { await post(`/sessions/${r.session_id}/status`, { status: 'Completed' }); reload(); q.reload() }} done="Session completed.">Done</Act><Act small kind="danger" run={async () => { await post(`/sessions/${r.session_id}/status`, { status: 'Missed' }); reload(); q.reload() }} done="Marked as missed. The coordinator was notified.">Missed</Act></span> }]} /></Card>
}

function Assets() {
  const q = useApi('/devices'), [tab, setTab] = useState('all'), [text, setText] = useState(''), [open, setOpen] = useState(null)
  return <Load q={q}>{d => {
    const f = { all: () => true, ready: x => x.ready, not: x => !x.ready, risk: x => x.risk >= 50 }, rows = d.rows.filter(f[tab]).filter(x => `${x.device_id} ${x.device_type} ${x.manufacturer} ${x.zone_label}`.toLowerCase().includes(text.toLowerCase())).sort((a, b) => b.risk - a.risk)
    return <Card title="Devices" sub={`Telemetry as of ${when(d.telemetry_as_of)}`} right={<><SearchBox value={text} onChange={setText} placeholder="Find a device" /><Tabs value={tab} onChange={setTab} items={[['all', 'All', d.rows.length], ['ready', 'Ready'], ['not', 'Not ready'], ['risk', 'High risk']]} /></>}>
      <Table rows={rows} keyOf={r => r.device_id} onRow={r => setOpen(r.device_id)} cols={[{ h: 'Device', r: r => <><b>{r.device_type}</b><small>{r.device_id} · {r.manufacturer} {r.model}</small></> }, { h: 'Where', k: 'zone_label' }, { h: 'State', r: r => r.ready ? <Badge tone="teal">Ready</Badge> : <><Badge tone="red">Not ready</Badge><small>{r.blocks.filter(b => b !== 'in use by a patient').join('; ')}</small></> }, { h: 'Health', num: true, k: 'health_score' }, { h: 'Battery', num: true, r: r => `${r.battery_percent}%` }, { h: 'Failure risk', num: true, r: r => <Badge tone={r.risk >= 50 ? 'red' : r.risk >= 25 ? 'amber' : 'teal'}>{r.risk}</Badge> }, { h: 'Maintenance due', k: 'next_maintenance_due' }]} />
      {open && <DeviceDrawer id={open} data={d} onClose={() => setOpen(null)} reload={q.reload} />}</Card>
  }}</Load>
}

function Recalls() {
  const q = useApi('/recalls'), { me, startWorkflow } = useApp(), [tab, setTab] = useState('open')
  return <Load q={q}>{d => { const rows = d.rows.filter(r => tab === 'all' || (r.status !== 'Closed')); return <><Card title="Recalls" sub="Matched by recorded device id" right={<Tabs value={tab} onChange={setTab} items={[['open', 'Open'], ['all', 'All', d.rows.length]]} />}><Table max={12} rows={rows} keyOf={r => r.recall_case_id} cols={[
    { h: 'Recall', r: r => <><b>{r.recall_case_id}</b><small>{r.recall_version}</small></> }, { h: 'Device', r: r => <>{r.device_type}<small>{r.device_id} · {r.dm} {r.dmodel}</small></> }, { h: 'Hospital', k: 'hospital_name' }, { h: 'Severity', r: r => <Badge value={r.severity} /> }, { h: 'Status', r: r => <><Badge value={r.status} />{r.with_patient && <Badge tone="red">With a patient</Badge>}</> }, { h: 'Action', r: r => r.recommended_action },
    { h: '', r: r => me.start.includes('DEVICE_RECALL') && r.status !== 'Closed' && !r.ticket_id ? <Btn small kind="primary" onClick={() => startWorkflow({ workflow: 'DEVICE_RECALL', recall_case_id: r.recall_case_id })}>Respond</Btn> : r.ticket_id ? <small>{r.ticket_id}</small> : null }]} /></Card>
    {d.campaign && <Card title={d.campaign.campaign_name} sub={`Target ${d.campaign.target_firmware_version} · ${d.campaign.success_count} updated, ${d.campaign.offline_count} offline, ${d.campaign.failed_rollback_count} rolled back, ${d.campaign.excluded_count} excluded`}><Table max={10} rows={d.executions} keyOf={r => r.execution_id} cols={[{ h: 'Device', r: r => <>{r.device_type}<small>{r.device_id}</small></> }, { h: 'Hospital', k: 'hospital_name' }, { h: 'Outcome', r: r => <Badge tone={/success/i.test(r.outcome) ? 'teal' : 'amber'}>{r.outcome}</Badge> }, { h: 'Version now', r: r => r.resulting_firmware_version || 'Unchanged' }, { h: 'Detail', k: 'result_detail' }]} /></Card>}</> }}</Load>
}

function Stock() {
  const q = useApi('/supply'), { go } = useApp(), [text, setText] = useState('')
  return <Load q={q}>{d => <div className="split"><Card title="Stock by hub" sub="Lowest cover first" right={<SearchBox value={text} onChange={setText} placeholder="Find an item or hub" />}><Table max={15} rows={d.rows.filter(r => `${r.item_name} ${r.name}`.toLowerCase().includes(text.toLowerCase()))} keyOf={r => r.inventory_id} cols={[{ h: 'Item', r: r => <b>{r.item_name}</b> }, { h: 'Hub', r: r => <>{r.name}{r.operational_status !== 'Operational' && <Badge value={r.operational_status} />}</> }, { h: 'Available', num: true, r: r => num(r.available_qty) }, { h: 'Reserved', num: true, r: r => num(r.reserved_qty) }, { h: 'Reorder at', num: true, r: r => num(r.reorder_threshold) }, { h: 'Cover', r: r => <Badge tone={r.cover <= 1 ? 'red' : r.cover < 1.5 ? 'amber' : 'teal'}>{r.cover.toFixed(1)}×</Badge> }]} /></Card>
    <Card title="Patients close to running out" sub="Item totals only" right={<Btn small onClick={() => go('procurement')}>Procurement</Btn>}><Table rows={d.patients_at_risk} cols={[{ h: 'Item', k: 'item_name' }, { h: 'Patients', num: true, k: 'n' }, { h: 'Fewest days left', num: true, k: 'days' }]} /></Card></div>}</Load>
}

function Hospitals() {
  const q = useApi('/region'), { go } = useApp(), [text, setText] = useState('')
  return <Load q={q}>{d => <Card title="Hospitals" sub="Occupancy across the network" right={<><SearchBox value={text} onChange={setText} placeholder="Find a hospital" /><Btn small onClick={() => go('gis')}>Open map</Btn></>}><Table max={10} rows={d.hospitals.filter(h => `${h.hospital_name} ${h.city}`.toLowerCase().includes(text.toLowerCase())).sort((a, b) => b.occupancy_rate - a.occupancy_rate)} keyOf={r => r.hospital_id} cols={[{ h: 'Hospital', r: r => <b>{r.hospital_name}</b> }, { h: 'City', r: r => `${r.city}, ${r.state}` }, { h: 'Occupancy', num: true, r: r => <Badge tone={r.occupancy_rate > .9 ? 'red' : r.occupancy_rate > .8 ? 'amber' : 'teal'}>{Math.round(r.occupancy_rate * 100)}%</Badge> }, { h: 'Active alerts', num: true, r: r => d.alerts.filter(a => a.hospital_id === r.hospital_id).length }]} /></Card>}</Load>
}

function Quick() {
  const { go } = useApp()
  return <Card title="Go to"><div className="row wrap">{[['workforce', 'Staff load and patient assignment'], ['care-gaps', 'Care gap radar'], ['tracker', 'Find a device'], ['handover', 'Shift handover']].map(([s, l]) => <Btn key={s} onClick={() => go(s)}>{l}</Btn>)}</div></Card>
}
