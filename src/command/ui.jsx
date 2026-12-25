import React, { createContext, useContext, useEffect, useId, useRef, useState } from 'react'
import { AlertTriangle, CheckCircle2, ChevronRight, Loader2, RefreshCw, Search, X } from 'lucide-react'
import { words } from './api'

/** App context: me, go(screen, params), toast(text, tone), startWorkflow({workflow, ...}), params, refreshPulse */
export const App = createContext(null)
export const useApp = () => useContext(App)

const TONES = {
  critical: 'red', high: 'red', breached: 'red', failed: 'red', rejected: 'red', offline: 'red', delayed: 'red', exception: 'red', 'no-go': 'red', missed: 'red', escalated: 'red', declined: 'red', disrupted: 'red',
  medium: 'amber', moderate: 'amber', at_risk: 'amber', awaiting_approval: 'amber', maintenance: 'amber', caution: 'amber', degraded: 'amber', pending: 'amber', open: 'amber', active: 'amber', need_approval: 'amber', order_approval: 'amber', identified: 'amber', 'on leave': 'amber',
  low: 'teal', completed: 'teal', operational: 'teal', go: 'teal', on_track: 'teal', delivered: 'teal', approved: 'teal', resolved: 'teal', received: 'teal', closed: 'grey', available: 'teal', connected: 'teal', enabled: 'teal', yes: 'teal',
  running: 'blue', 'in transit': 'blue', scheduled: 'blue', assigned: 'blue', dispatched: 'blue', 'on site': 'blue', ordered: 'blue', monitoring: 'blue', 'in progress': 'blue',
}
export const toneOf = v => TONES[String(v ?? '').toLowerCase()] || 'grey'

export const Badge = ({ children, tone, value }) => <span className={`badge t-${tone || toneOf(value ?? children)}`}>{children ?? words(value)}</span>

export function Btn({ children, kind = '', icon: Icon, busy, small, ...p }) {
  return <button type="button" {...p} className={`btn ${kind} ${small ? 'small' : ''} ${p.className || ''}`} disabled={p.disabled || busy}>
    {busy ? <Loader2 size={15} className="spin" /> : Icon && <Icon size={15} />}{children}</button>
}

/** Button bound to an async action: shows progress, reports the outcome, blocks double clicks. */
export function Act({ run, done, children, ...p }) {
  const { toast, refreshPulse } = useApp()
  const [busy, setBusy] = useState(false)
  const live = useRef(true)
  useEffect(() => { live.current = true; return () => { live.current = false } }, [])
  return <Btn {...p} busy={busy} onClick={async e => {
    e.stopPropagation()
    setBusy(true)
    try { const r = await run(); if (done) toast(typeof done === 'function' ? done(r) : done); refreshPulse?.() } catch (err) { toast(err.message, 'red') } finally { if (live.current) setBusy(false) }
  }}>{children}</Btn>
}

export function Card({ title, sub, right, children, className = '', tight, ...p }) {
  return <section className={`card ${className} ${tight ? 'tight' : ''}`} {...p}>
    {(title || right) && <header className="card-h"><div>{title && <h2>{title}</h2>}{sub && <p>{sub}</p>}</div>{right && <div className="card-r">{right}</div>}</header>}
    {children}</section>
}

/** Loading, error, empty and data states for one request. Stale data stays visible with a notice. */
export function Load({ q, children, empty }) {
  if (q.data) return <>{q.error && <Notice tone="red" action={<Btn small icon={RefreshCw} onClick={q.reload}>Try again</Btn>}>{q.error.message} Showing the last loaded data.</Notice>}
    {empty && empty.when(q.data) ? <Empty>{empty.text}</Empty> : children(q.data)}</>
  if (q.error) return <Notice tone="red" action={<Btn small icon={RefreshCw} onClick={q.reload}>Try again</Btn>}>{q.error.message}</Notice>
  return <div className="loading" role="status"><Loader2 size={18} className="spin" />Loading</div>
}
export const Empty = ({ children }) => <div className="empty"><CheckCircle2 size={20} />{children}</div>
export const Notice = ({ tone = 'blue', children, action }) => <div className={`notice t-${tone}`} role={tone === 'red' ? 'alert' : 'note'}><AlertTriangle size={16} /><div>{children}</div>{action}</div>

export function Table({ cols, rows, onRow, keyOf, empty = 'Nothing to show.', max = 50 }) {
  const [n, setN] = useState(max)
  if (!rows?.length) return <Empty>{empty}</Empty>
  return <div className="table-wrap" tabIndex={0} role="region" aria-label="Table"><table><thead><tr>{cols.map(c => <th key={c.h} className={c.num ? 'num' : ''}>{c.h}</th>)}</tr></thead>
    <tbody>{rows.slice(0, n).map((r, i) => <tr key={keyOf ? keyOf(r) : i} className={onRow ? 'click' : ''} tabIndex={onRow ? 0 : undefined}
      onClick={onRow && (() => onRow(r))} onKeyDown={onRow && (e => e.key === 'Enter' && e.target === e.currentTarget && onRow(r))}>{cols.map(c => <td key={c.h} className={c.num ? 'num' : ''}>{c.r ? c.r(r) : r[c.k]}</td>)}</tr>)}</tbody></table>
    {rows.length > n && <div className="more"><Btn small onClick={() => setN(n + 100)}>Show more ({rows.length - n} left)</Btn></div>}</div>
}

export function Modal({ title, sub, children, onClose, foot, wide }) {
  const ref = useRef(null), id = useId()
  const close = useRef(onClose); close.current = onClose
  useEffect(() => {
    const last = document.activeElement
    ref.current?.focus()
    const key = e => {
      if (e.key === 'Escape') close.current()
      if (e.key !== 'Tab') return
      const f = [...ref.current.querySelectorAll('button,input,select,textarea,a[href],[tabindex="0"]')].filter(x => !x.disabled)
      if (!f.length) return
      if (e.shiftKey && (document.activeElement === f[0] || document.activeElement === ref.current)) { e.preventDefault(); f.at(-1).focus() }
      else if (!e.shiftKey && document.activeElement === f.at(-1)) { e.preventDefault(); f[0].focus() }
    }
    document.addEventListener('keydown', key)
    return () => { document.removeEventListener('keydown', key); last?.focus?.() }
  }, [])
  return <div className="scrim" onMouseDown={e => e.target === e.currentTarget && onClose()}>
    <div className={`modal ${wide ? 'wide' : ''}`} role="dialog" aria-modal="true" aria-labelledby={id} tabIndex={-1} ref={ref}>
      <header><div><h2 id={id}>{title}</h2>{sub && <p>{sub}</p>}</div><button className="icon" aria-label="Close" onClick={onClose}><X size={18} /></button></header>
      <div className="modal-b">{children}</div>{foot && <footer>{foot}</footer>}</div></div>
}

export function Field({ label, hint, children }) {
  return <label className="field"><span>{label}</span>{children}{hint && <small>{hint}</small>}</label>
}
export const Select = ({ value, onChange, options, ...p }) => <select value={value} onChange={e => onChange(e.target.value)} {...p}>{options.map(o => { const [v, l] = Array.isArray(o) ? o : [o, o]; return <option key={v} value={v}>{l}</option> })}</select>
export const Tabs = ({ value, onChange, items, label = 'View' }) => <div className="tabs" role="group" aria-label={label}>{items.map(([v, l, n]) => <button key={v} type="button" aria-pressed={v === value} className={v === value ? 'on' : ''} onClick={() => onChange(v)}>{l}{n != null && <em>{n}</em>}</button>)}</div>
export const SearchBox = ({ value, onChange, placeholder }) => <label className="search"><Search size={15} /><input value={value} onChange={e => onChange(e.target.value)} placeholder={placeholder} aria-label={placeholder} /></label>

export function Kpis({ items, icons = [] }) {
  const { go, me } = useApp()
  return <div className="kpis">{items.map((k, i) => {
    const Icon = icons[i], can = k.screen && me.screens.includes(k.screen)
    const inner = <>{Icon && <span className={`tile t-${k.tone}`}><Icon size={20} /></span>}<span className="kpi-t"><b>{k.value}</b><strong>{k.label}</strong><small>{k.note}</small></span>{can && <ChevronRight size={16} className="chev" />}</>
    return can ? <button key={k.label} type="button" className="kpi" onClick={() => go(k.screen)}>{inner}</button> : <div key={k.label} className="kpi">{inner}</div>
  })}</div>
}

/** Chart colours come from the theme tokens (--c-*) in command.css. */
const COLOR = { teal: 'var(--c-teal)', blue: 'var(--c-blue)', red: 'var(--c-red)', orange: 'var(--c-amber)', amber: 'var(--c-amber)', navy: 'var(--c-navy)', grey: 'var(--c-grey)', violet: 'var(--c-violet)', purple: 'var(--c-violet)', green: 'var(--c-teal)' }
export function Donut({ center, unit, parts }) {
  const total = parts.reduce((s, p) => s + p.value, 0)
  let at = 0
  return <div className="donut"><svg viewBox="0 0 120 120" role="img" aria-label={parts.map(p => `${p.label} ${p.value}`).join(', ')}>
    <circle cx="60" cy="60" r="46" fill="none" style={{ stroke: 'var(--track)' }} strokeWidth="14" />
    {total > 0 && parts.filter(p => p.value).map(p => { const len = p.value / total * 289.03, el = <circle key={p.label} cx="60" cy="60" r="46" fill="none" style={{ stroke: COLOR[p.tone] }} strokeWidth="14" strokeDasharray={`${Math.max(1, len - 2)} 289.03`} strokeDashoffset={-at} transform="rotate(-90 60 60)" />; at += len; return el })}
    <text x="60" y="60" textAnchor="middle" className="d-n">{center}</text><text x="60" y="76" textAnchor="middle" className="d-u">{unit}</text></svg>
    <ul>{parts.map(p => <li key={p.label}><i style={{ background: COLOR[p.tone] }} />{p.label}<b>{p.value}</b></li>)}</ul></div>
}
export const Bars = ({ bars, max }) => bars.length ? <ul className="bars">{bars.map((b, i) => <li key={b.label + i}><span>{b.label}</span><b>{b.text}</b><div><i style={{ width: `${Math.max(b.value ? 2 : 0, Math.min(100, b.value / (max || 1) * 100))}%`, background: COLOR[b.tone] || COLOR.blue }} /></div></li>)}</ul> : <Empty>No records.</Empty>
export const Charts = ({ items }) => <div className="grid3">{items.map(c => <Card key={c.title} title={c.title} sub={c.sub}>{c.type === 'donut' ? <Donut {...c} /> : <Bars {...c} />}{c.foot && <p className="foot">{c.foot}</p>}</Card>)}</div>

export function Ring({ value, label, size = 128 }) {
  const c = value >= 80 ? COLOR.teal : value >= 50 ? COLOR.amber : COLOR.red
  return <svg className="ring" viewBox="0 0 120 120" width={size} height={size} role="img" aria-label={`${label}: ${value} of 100`}><circle cx="60" cy="60" r="50" fill="none" style={{ stroke: 'var(--track)' }} strokeWidth="10" />
    <circle cx="60" cy="60" r="50" fill="none" style={{ stroke: c, filter: 'drop-shadow(0 0 6px ' + c + ')' }} strokeWidth="10" strokeLinecap="round" strokeDasharray={`${value / 100 * 314.16} 314.16`} transform="rotate(-90 60 60)" /><text x="60" y="63" textAnchor="middle" className="d-n">{value}</text><text x="60" y="80" textAnchor="middle" className="d-u">{label}</text></svg>
}

/** "Needs you now": live items only, each with one working action. */
export function Needs({ items, title = 'Needs you now', sub = 'From live records' }) {
  const { go, me, startWorkflow } = useApp()
  const act = n => {
    if (n.run_id) return go('workflows', { run: n.run_id })
    if (n.start && me.start.includes(n.start.workflow)) return startWorkflow(n.start)
    if (me.screens.includes(n.screen)) return go(n.screen)
    return go('workflows')
  }
  return <Card title={title} sub={sub} right={<Badge tone={items.length ? 'amber' : 'teal'}>{items.length} open</Badge>}>{items.length ? <ul className="needs">{items.map((n, i) => <li key={i}><i className={`bar t-${n.tone}`} /><div><b>{n.title}</b><span>{n.note}</span></div><Btn kind="primary" small onClick={() => act(n)}>{n.start && !me.start.includes(n.start.workflow) ? 'Open' : n.action}</Btn></li>)}</ul> : <Empty>Nothing needs a decision from you.</Empty>}</Card>
}
export const Dl = ({ items }) => <dl className="dl">{items.filter(Boolean).map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v ?? '–'}</dd></div>)}</dl>
export const Page = ({ title, sub, right, children }) => <><div className="page-h"><div><h1>{title}</h1>{sub && <p>{sub}</p>}</div>{right && <div className="page-r">{right}</div>}</div><div className="stack">{children}</div></>
export const PRESETS = [['', 'Live forecast'], ['clear', 'Demo: clear evening'], ['rain', 'Demo: heavy rain'], ['storm', 'Demo: thunderstorm'], ['ice', 'Demo: freezing rain'], ['heat', 'Demo: extreme heat'], ['fog', 'Demo: dense fog']]
