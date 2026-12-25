import React, { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { Info, MessageSquareText, MousePointerClick, X } from 'lucide-react'
import { useApi } from './api'
import { canUseCopilot } from './Copilot'
import { describe, EXPLAIN } from './explain'
import { Badge, Btn } from './ui'

const AI = { not_configured: 'not configured, rules only', configured_untested: 'configured, not used yet', connected: 'connected', unavailable: 'last call failed', circuit_open: 'paused after errors' }
const OURS = '.explain-pop, .explain-bar, [data-explain="explain"]'

/** Ask the Copilot panel a question (Assistants listens for this event). */
export const askCopilot = text => window.dispatchEvent(new CustomEvent('cc-assistant', { detail: { open: 'copilot', ask: text } }))

/**
 * Explain mode. While it is on, a click shows what the element is instead of using it, on every screen and for every
 * persona. Esc or the Explain button ends it.
 */
export default function ExplainMode({ me, screen, onClose }) {
  const [info, setInfo] = useState(null), [hover, setHover] = useState(null), [about, setAbout] = useState(false)
  const agentsQ = useApi('/agents'), pop = useRef(null), [pos, setPos] = useState(null)
  const agents = useMemo(() => Object.fromEntries((agentsQ.data?.rows || []).map(a => [a.id, a])), [agentsQ.data])
  const ctx = useRef({}); ctx.current = { me, screen, agents }

  useEffect(() => {
    const ours = e => e.target.closest?.(OURS)
    const block = e => { if (!ours(e)) { e.preventDefault(); e.stopPropagation() } }
    const click = e => {
      if (ours(e)) return
      e.preventDefault(); e.stopPropagation()
      const d = describe(e.target, ctx.current)
      setInfo({ ...d, rect: d.el.getBoundingClientRect() }); setHover(null)
    }
    const over = e => { if (!ours(e)) { const d = describe(e.target, ctx.current); setHover(d.el.getBoundingClientRect()) } }
    const key = e => { if (e.key === 'Escape') { e.stopPropagation(); info ? setInfo(null) : onClose() } }
    const opts = { capture: true }
    document.addEventListener('click', click, opts)
    for (const t of ['mousedown', 'pointerdown', 'submit', 'dblclick']) document.addEventListener(t, block, opts)
    document.addEventListener('mouseover', over, opts)
    document.addEventListener('keydown', key, opts)
    return () => {
      document.removeEventListener('click', click, opts)
      for (const t of ['mousedown', 'pointerdown', 'submit', 'dblclick']) document.removeEventListener(t, block, opts)
      document.removeEventListener('mouseover', over, opts)
      document.removeEventListener('keydown', key, opts)
    }
  }, [info, onClose])

  // Place the brief beside the element, inside the window.
  useLayoutEffect(() => {
    if (!info || !pop.current) return setPos(null)
    const r = info.rect, w = pop.current.offsetWidth, h = pop.current.offsetHeight, vw = window.innerWidth, vh = window.innerHeight, m = 10
    let top = r.bottom + m
    if (top + h > vh - m) top = r.top - h - m
    if (top < m) top = Math.max(m, Math.min(vh - h - m, r.top + r.height / 2 - h / 2))
    setPos({ top, left: Math.max(m, Math.min(vw - w - m, r.left + r.width / 2 - w / 2)) })
  }, [info])

  const box = r => r && { top: r.top - 3, left: r.left - 3, width: r.width + 6, height: r.height + 6 }
  return <>
    <div className="explain-bar" role="status"><MousePointerClick size={16} aria-hidden="true" /><span><b>Explain mode.</b> Click anything to see what it is. Press Esc or Explain again to finish.</span>
      <Btn small icon={Info} onClick={() => setAbout(!about)} aria-expanded={about}>About your view</Btn><Btn small icon={X} onClick={onClose}>Done</Btn>
      {about && <div className="explain-about"><p>{EXPLAIN[me.scope]}</p><p>Figures come from the Care Compass database. Agents read records and recommend. A named person approves every change to a device, visit, nurse or shipment.</p>
        <p>Gemini: <Badge tone={me.ai === 'connected' ? 'teal' : 'amber'}>{AI[me.ai] || me.ai}</Badge></p><p>All patient records are synthetic. Records marked DEMO were added so workflows have current dates.</p>
        <p>You can approve: {me.gates.length ? me.gates.map(g => g.replaceAll('_', ' ')).join(', ') : 'nothing in this role'}.</p></div>}
    </div>
    {hover && !info && <div className="explain-hl" style={box(hover)} aria-hidden="true" />}
    {info && <>
      <div className="explain-hl on" style={box(info.rect)} aria-hidden="true" />
      <section ref={pop} className="explain-pop" role="dialog" aria-label={`About ${info.title}`} style={pos || { visibility: 'hidden', top: 0, left: 0 }}>
        <header><small>{info.kind}</small><b>{info.title}</b><button type="button" className="icon" aria-label="Close explanation" onClick={() => setInfo(null)}><X size={16} /></button></header>
        {info.lines.map((l, i) => <p key={i}>{l}</p>)}
        {info.terms.length > 0 && <dl>{info.terms.map(t => <div key={t.term}><dt>{t.term}</dt><dd>{t.text}</dd></div>)}</dl>}
        {info.page && <p className="mute"><b>On this page.</b> {info.page}</p>}
        {['Indicator', 'Record', 'Section', 'Chart', 'This page'].includes(info.kind) && <p className="mute"><b>Your view.</b> {info.scope}</p>}
        {canUseCopilot(me) && <Btn small icon={MessageSquareText} onClick={() => { askCopilot(`Explain "${info.title}" on the ${screen.replace(/-/g, ' ')} page${info.kind === 'Indicator' ? ' and what it means for me now' : ''}.`); setInfo(null); onClose() }}>Ask Copilot about this</Btn>}
      </section></>}
  </>
}
