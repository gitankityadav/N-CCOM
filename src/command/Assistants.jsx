import React, { useEffect, useState } from 'react'
import { X } from 'lucide-react'
import sarahImage from '../assets/sarah_robot.png'
import { COPILOT, CopilotChat, canUseCopilot } from './Copilot'
import { SarahChat, canUseSarah } from './Sarah'

// The two floating assistants, bottom right as in the reference design: Copilot above, Sarah below.
// Each appears only when the person's role may use it; the server enforces the same rules.
const KINDS = {
  copilot: { title: COPILOT, sub: 'Operations information assistant', image: '/copilot-nurse.svg', Body: CopilotChat, can: canUseCopilot },
  sarah: { title: 'Sarah', sub: 'Coordinates the care agents H1 to H6', image: sarahImage, Body: SarahChat, can: canUseSarah },
}

export default function Assistants({ me }) {
  const [open, setOpen] = useState(null), [seed, setSeed] = useState(null)
  const shown = Object.entries(KINDS).filter(([, k]) => k.can(me))
  // Other parts of the app (Explain mode) can open an assistant with a question.
  useEffect(() => {
    const f = e => { const { open: id, ask } = e.detail || {}; if (!KINDS[id]?.can(me)) return; setOpen(id); if (ask) setSeed({ id, text: ask, n: Date.now() }) }
    window.addEventListener('cc-assistant', f); return () => window.removeEventListener('cc-assistant', f)
  }, [me])
  useEffect(() => {
    if (!open) return
    const f = e => { if (e.key === 'Escape') setOpen(null) }
    window.addEventListener('keydown', f); return () => window.removeEventListener('keydown', f)
  }, [open])
  if (!shown.length) return null
  const k = open && KINDS[open]
  return <>
    {/* Both panels stay mounted once opened, so a conversation survives closing and reopening. */}
    {shown.map(([id, kind]) => <Panel key={id} id={id} kind={kind} open={open === id} close={() => setOpen(null)} seed={seed?.id === id ? seed : null} />)}
    <div className="assist" data-open={open || undefined}>
      {shown.map(([id, kind]) => <button key={id} type="button" className={`launch ${id} ${open === id ? 'on' : ''}`} data-explain={`launch-${id}`} onClick={() => setOpen(open === id ? null : id)}
        aria-label={`${open === id ? 'Close' : 'Open'} ${kind.title}`} aria-expanded={open === id} aria-controls={`${id}-panel`} title={kind.title}>
        <img src={kind.image} alt="" /></button>)}
    </div>
    {k && <span className="sr-only" role="status">{k.title} is open</span>}
  </>
}

function Panel({ id, kind, open, close, seed }) {
  const [seen, setSeen] = useState(open)
  useEffect(() => { if (open) setSeen(true) }, [open])
  if (!seen) return null
  const { Body } = kind
  return <section className={`assist-panel ${id}`} id={`${id}-panel`} role="dialog" aria-modal="false" aria-labelledby={`${id}-title`} hidden={!open}>
    <header><img src={kind.image} alt="" /><div><b id={`${id}-title`}>{kind.title}</b><small>{kind.sub}</small></div><button type="button" className="icon" onClick={close} aria-label={`Close ${kind.title}`}><X size={18} /></button></header>
    <div className="assist-body"><Body compact onNavigate={close} seed={seed} /></div>
  </section>
}
