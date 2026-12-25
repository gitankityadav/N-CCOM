import React, { Suspense, lazy, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Bell, ChevronLeft, ChevronRight, CloudSun, LogOut, Menu, Moon, Sparkles, Sun, X } from 'lucide-react'
import './command.css'
import { ago, call, post, session, useApi, time } from './api'
import { App, Badge, Btn, Empty, Load, Notice } from './ui'
import { SCREENS, menuFor, parseHash, toHash } from './nav'
import { StartWorkflow } from './screens/workflows'

const file = { work: () => import('./screens/workflows'), home: () => import('./screens/home'), agents: () => import('./screens/agents'), care: () => import('./screens/care'), devices: () => import('./screens/devices'), supply: () => import('./screens/supply'), spatial: () => import('./screens/spatial'), govern: () => import('./screens/govern'), admin: () => import('./screens/admin') }
const at = (f, name) => lazy(() => file[f]().then(m => ({ default: m[name] })))
export const VIEWS = {
  'command-center': at('home', 'Home'), coordination: at('home', 'Home'), 'my-shift': at('home', 'Home'), network: at('home', 'Home'), 'asset-health': at('home', 'Home'), service: at('home', 'Home'), supply: at('home', 'Home'),
  workflows: at('work', 'Workflows'), operations: at('work', 'Operations'), missions: at('work', 'Missions'),
  patients: at('care', 'Patients'), 'care-plans': at('care', 'Patients'), visits: at('care', 'Visits'), 'field-phone': at('care', 'FieldPhone'), workforce: at('care', 'Workforce'), handover: at('care', 'Handover'), ar: at('care', 'Bedside'),
  tracker: at('devices', 'Tracker'), 'work-orders': at('devices', 'WorkOrders'), 'care-gaps': at('devices', 'CareGaps'), 'device-gaps': at('devices', 'DeviceGaps'), forecast: at('devices', 'Forecast'),
  shipments: at('supply', 'Shipments'), procurement: at('supply', 'Procurement'),
  gis: at('spatial', 'Gis'), twin3d: at('spatial', 'Twin3d'), weather: at('spatial', 'Weather'),
  escalations: at('govern', 'Escalations'), whatif: at('govern', 'WhatIf'), analytics: at('govern', 'Analytics'), scenarios: at('govern', 'Scenarios'), compliance: at('govern', 'Compliance'), audit: at('govern', 'Audit'),
  ask: at('agents', 'Ask'), swarm: at('agents', 'Swarm'), atlas: at('agents', 'Atlas'),
  admin: at('admin', 'System'), users: at('admin', 'UsersRoles'), 'agent-runs': at('admin', 'AgentRuns'), security: at('admin', 'Security'),
}

class Boundary extends React.Component {
  state = { error: null }
  static getDerivedStateFromError(error) { return { error } }
  componentDidUpdate(p) { if (p.id !== this.props.id && this.state.error) this.setState({ error: null }) }
  render() { return this.state.error ? <Notice tone="red" action={<Btn small onClick={() => window.location.reload()}>Reload</Btn>}>This screen could not be shown. Your saved work is not affected.</Notice> : this.props.children }
}

const EXPLAIN = {
  hospital: 'You see records for your hospital only.', own_patients: 'You see patients assigned to you, and device positions in your hospital without other patients’ names.', network: 'You see operational records for every hospital. Patient names are hidden.',
}

export default function CommandApp({ onSignOut, onClassic }) {
  const me = useApi('/me')
  if (!me.data) return <div className="cc boot"><Load q={me}>{() => null}</Load>{me.error && <Btn onClick={onSignOut}>Back to sign in</Btn>}</div>
  return <Shell me={me.data} onSignOut={onSignOut} onClassic={onClassic} />
}

function Shell({ me, onSignOut, onClassic }) {
  const [route, setRoute] = useState(() => parseHash(window.location.hash))
  const [slim, setSlim] = useState(false), [drawer, setDrawer] = useState(false), [panel, setPanel] = useState(null)
  // Dark is the default look; the header button switches to light and remembers the choice.
  const [dark, setDark] = useState(() => { try { return localStorage.getItem('cc-theme') !== 'light' } catch { return true } })
  const [toastMsg, setToast] = useState(null), [start, setStart] = useState(null), [now, setNow] = useState(new Date())
  const timer = useRef(0), main = useRef(null)
  const pulse = useApi('/pulse', { poll: 8000 })
  const screen = me.screens.includes(route.screen) ? route.screen : me.home
  const denied = route.screen && !me.screens.includes(route.screen)

  useEffect(() => { const f = () => { setRoute(parseHash(window.location.hash)); setDrawer(false); setPanel(null) }; window.addEventListener('hashchange', f); return () => window.removeEventListener('hashchange', f) }, [])
  useEffect(() => { const t = setInterval(() => setNow(new Date()), 20000); return () => clearInterval(t) }, [])
  useEffect(() => { document.title = `${SCREENS[screen][0]} · Care Compass`; main.current?.scrollTo(0, 0) }, [screen])
  const go = useCallback((id, params) => { window.location.hash = toHash(id, params) }, [])
  const toast = useCallback((text, tone = 'teal') => { clearTimeout(timer.current); setToast({ text, tone }); timer.current = setTimeout(() => setToast(null), tone === 'red' ? 8000 : 4500) }, [])
  const refreshPulse = pulse.reload
  const startWorkflow = useCallback(async (s, now = false) => {
    if (!now) return setStart(s)
    try { const { workflow, ...body } = s; const r = await post(`/workflows/${workflow}/start`, body); refreshPulse(); go('workflows', { run: r.run_id }) } catch (e) { toast(e.message, 'red') }
  }, [go, toast, refreshPulse])
  const ctx = useMemo(() => ({ me, go, toast, startWorkflow, params: route.params, screen, refreshPulse }), [me, go, toast, startWorkflow, route.params, screen, refreshPulse])
  const View = VIEWS[screen], menu = menuFor(me.screens)
  const theme = () => { const d = !dark; setDark(d); try { localStorage.setItem('cc-theme', d ? 'dark' : 'light') } catch { /* preference only */ } }

  return <App.Provider value={ctx}><div className={`cc ${dark ? '' : 'light'} ${slim ? 'slim' : ''}`}>
    <a className="skip" href="#main" onClick={e => { e.preventDefault(); main.current?.focus() }}>Skip to content</a>
    <nav className={`side ${drawer ? 'open' : ''}`} aria-label="Main">
      <div className="brand"><Mark /><div><b>CARE COMPASS</b><span>{me.persona}</span></div><button className="icon only-m" aria-label="Close menu" onClick={() => setDrawer(false)}><X size={18} /></button></div>
      <div className="menu">{menu.map(([g, ids]) => <div key={g}><h3>{g}</h3>{ids.map(id => { const [l, I] = SCREENS[id]; return <button key={id} type="button" title={slim ? l : undefined} aria-current={id === screen ? 'page' : undefined} onClick={() => { go(id); setDrawer(false) }}><I size={18} /><span>{l}</span>{id === 'workflows' && pulse.data?.decisions > 0 && <em>{pulse.data.decisions}</em>}</button> })}</div>)}</div>
      <button className="collapse" type="button" onClick={() => setSlim(!slim)} aria-label={slim ? 'Expand menu' : 'Collapse menu'}>{slim ? <ChevronRight size={16} /> : <><ChevronLeft size={16} /><span>Collapse</span></>}</button>
    </nav>
    {drawer && <div className="shade" onClick={() => setDrawer(false)} />}
    <div className="body">
      <Ticker me={me} />
      <header className="top">
        <button className="icon only-m" aria-label="Open menu" onClick={() => setDrawer(true)}><Menu size={20} /></button>
        <div className="who"><b>{me.network ? 'All hospitals' : me.hospital?.hospital_name}</b><span>{me.name} · {me.persona}</span></div>
        <div className="top-r">
          <span className="clock">{now.toLocaleDateString([], { weekday: 'short', day: 'numeric', month: 'short' })} · {time(now)}</span>
          {me.screens.includes('weather') && <WeatherChip onClick={() => go('weather')} />}
          {me.gates.length > 0 && <button className={`chip ${pulse.data?.decisions ? 't-amber' : ''}`} type="button" onClick={() => go('workflows')}>{pulse.data?.decisions ?? '–'} to decide</button>}
          <button className="chip" type="button" onClick={() => setPanel(panel === 'explain' ? null : 'explain')} aria-expanded={panel === 'explain'}><Sparkles size={15} />Explain</button>
          <button className="icon" type="button" aria-label={`Notifications, ${pulse.data?.unread ?? 0} unread`} aria-expanded={panel === 'bell'} onClick={() => setPanel(panel === 'bell' ? null : 'bell')}><Bell size={18} />{pulse.data?.unread > 0 && <em>{pulse.data.unread}</em>}</button>
          <button className="icon" type="button" aria-label={dark ? 'Use light theme' : 'Use dark theme'} onClick={theme}>{dark ? <Sun size={18} /> : <Moon size={18} />}</button>
          <button className="avatar" type="button" aria-label="Your account" aria-expanded={panel === 'me'} onClick={() => setPanel(panel === 'me' ? null : 'me')}>{me.name.replace(/^Dr\.? /, '').split(' ').map(x => x[0]).slice(0, 2).join('')}</button>
        </div>
      </header>
      {panel && <><div className="pop-shade" onClick={() => setPanel(null)} /><aside className="pop" aria-label={panel}>
        {panel === 'bell' && <Inbox close={() => setPanel(null)} />}
        {panel === 'explain' && <div className="pop-b"><h2>What you are looking at</h2><p>{EXPLAIN[me.scope]}</p><p>Figures come from the Care Compass database. Agents read records and recommend. A named person approves every change to a device, visit, nurse or shipment.</p>
          <p>Gemini: <Badge tone={me.ai === 'connected' ? 'teal' : 'amber'}>{{ not_configured: 'not configured, rules only', configured_untested: 'configured, not used yet', connected: 'connected', unavailable: 'last call failed', circuit_open: 'paused after errors' }[me.ai] || me.ai}</Badge></p>
          <p>All patient records are synthetic. Records marked DEMO were added so workflows have current dates.</p>
          <p>You can approve: {me.gates.length ? me.gates.map(g => g.replaceAll('_', ' ')).join(', ') : 'nothing in this role'}.</p></div>}
        {panel === 'me' && <div className="pop-b"><h2>{me.name}</h2><p>{me.persona}</p><p className="mute">Session ends at {time(me.expires_at * 1000)}</p><div className="row">{onClassic && <Btn onClick={onClassic}>Classic view</Btn>}<Btn kind="primary" icon={LogOut} onClick={onSignOut}>Sign out</Btn></div></div>}
      </aside></>}
      <main id="main" ref={main} tabIndex={-1}>{denied && <Notice tone="amber">Your role does not include that screen, so this is your home screen.</Notice>}
        <Boundary id={screen}><Suspense fallback={<div className="loading">Loading</div>}><View key={screen} /></Suspense></Boundary></main>
    </div>
    {start && <StartWorkflow initial={start} onClose={() => setStart(null)} />}
    <div aria-live="polite" role="status">{toastMsg && <div className={`toast t-${toastMsg.tone}`}>{toastMsg.text}<button aria-label="Dismiss" onClick={() => setToast(null)}><X size={14} /></button></div>}</div>
  </div></App.Provider>
}

export const Mark = ({ size = 38 }) => <svg className="mark" width={size} height={size} viewBox="0 0 40 40" aria-hidden="true"><circle cx="20" cy="20" r="18" fill="none" stroke="#5cc8ff" strokeWidth="2" /><path d="M20 7l4.6 13L20 33l-4.6-13z" fill="#5cc8ff" /><path d="M20 20h4.6L20 33l-4.6-13z" fill="#fff" /></svg>

/** Live conditions for the hospital's city from the weather API; only a label when weather is disabled or unreachable. */
function WeatherChip({ onClick }) {
  const q = useApi('/weather', { poll: 900000 }), c = q.data?.current
  const level = c?.level, tone = level === 'no-go' ? 't-red' : level === 'caution' ? 't-amber' : level === 'go' ? 't-teal' : ''
  return <button className={`chip ${tone}`} type="button" onClick={onClick} title={c ? `${c.conditions || ''} · ${c.kind || 'current conditions'}` : 'Weather intelligence'}><CloudSun size={15} />{c && typeof c.temp_f === 'number' ? `${Math.round(c.temp_f)}°F · ${level === 'no-go' ? 'No-go' : level === 'caution' ? 'Caution' : 'Go'}` : 'Weather'}</button>
}

function Ticker({ me }) {
  const q = useApi('/agents/activity', { poll: 10000 })
  const { go } = React.useContext(App)
  const last = q.data?.rows?.slice(-3).reverse() || []
  return <div className="ticker"><i className={last[0]?.status === 'running' ? 'on' : ''} />{last.length ? last.map(r => <button key={r.step_id} type="button" onClick={() => go('workflows', { run: r.run_id })}><b>{r.agent_id}</b>{r.title}{r.summary ? `: ${r.summary}` : ''}<span>{ago(r.started_at)}</span></button>) : <span>No agent activity in your scope yet. Start a workflow to see each step here.</span>}</div>
}

function Inbox({ close }) {
  const q = useApi('/notifications'), { go, refreshPulse, me } = React.useContext(App)
  return <div className="pop-b"><div className="row between"><h2>Notifications</h2><Btn small disabled={!q.data?.rows.some(n => !n.read_at)} onClick={async () => { await post('/notifications/read').catch(() => { }); q.reload(); refreshPulse() }}>Mark all read</Btn></div>
    <Load q={q}>{d => d.rows.length ? <ul className="inbox">{d.rows.map(n => { const to = n.run_id && me.screens.includes('workflows') ? ['workflows', { run: n.run_id }] : me.screens.includes(n.screen) ? [n.screen] : null; const inner = <><Badge value={n.severity} /><b>{n.title}</b><span>{n.body}</span><small>{ago(n.created_at)}</small></>
      return <li key={n.notification_id} className={n.read_at ? '' : 'new'}>{to ? <button type="button" onClick={() => { go(...to); close() }}>{inner}</button> : <div>{inner}</div>}</li> })}</ul> : <Empty>No notifications.</Empty>}</Load></div>
}
export { call, session }
