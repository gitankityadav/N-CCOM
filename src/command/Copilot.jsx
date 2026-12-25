import React, { useEffect, useRef, useState } from 'react'
import { Send } from 'lucide-react'
import { post } from './api'
import { Badge, Btn, Card, Empty, Notice, useApp } from './ui'

// Copilot is the operations information assistant (agent S6, POST /api/command/ask). The Copilot screen and the
// floating Copilot panel both use this one conversation, so they share the backend, history handling and actions.
export const COPILOT = 'Copilot'
const ASK = { default: ['What is waiting for a decision?', 'Which devices are not ready?', 'Are any recalls open?'], 'Logistics Manager': ['Which stock is below the reorder point?', 'Are any shipments delayed?', 'What is the weather risk for deliveries?'], 'Vendor Service Manager': ['Which work orders are close to their SLA?', 'Which recalls are open?', 'Which devices are likely to fail?'], 'Patient Care Coordinator': ['Which sessions were missed?', 'Are any visits at risk from weather?', 'What is waiting for a decision?'], Administrator: ['How many workflows are running?', 'Are there data quality problems?', 'What does the audit record show?'] }
export const canUseCopilot = me => me.agents.includes('S6') && me.screens.includes('ask')
// Gemini answers use light Markdown: show **bold** and "* " bullets as text formatting, never as raw HTML.
const bold = line => line.split(/(\*\*[^*]+\*\*)/g).map((x, i) => /^\*\*[^*]+\*\*$/.test(x) ? <b key={i}>{x.slice(2, -2)}</b> : x)
export const Answer = ({ text }) => <p className="pre">{text.split('\n').map((l, i) => <React.Fragment key={i}>{i > 0 && '\n'}{bold(l.replace(/^(\s*)[*-] /, '$1• '))}</React.Fragment>)}</p>

export function CopilotChat({ compact = false, onNavigate, seed }) {
  const { me, go } = useApp(), [log, setLog] = useState([]), [text, setText] = useState(''), [busy, setBusy] = useState(false), end = useRef(null)
  useEffect(() => { end.current?.scrollIntoView({ block: 'nearest' }) }, [log, busy])
  const ask = async question => {
    if (!question.trim() || busy) return
    const history = log.filter(m => m.text).slice(-6).map(m => ({ role: m.me ? 'user' : 'assistant', content: m.text })); setLog(l => [...l, { me: true, text: question }]); setText(''); setBusy(true)
    try { const r = await post('/ask', { question, history }); setLog(l => [...l, { text: r.answer, ...r }]) } catch (e) { setLog(l => [...l, { error: e.message }]) } finally { setBusy(false) }
  }
  const asked = useRef(null)
  useEffect(() => { if (seed && asked.current !== seed.n) { asked.current = seed.n; ask(seed.text) } }, [seed]) // eslint-disable-line react-hooks/exhaustive-deps
  const open = a => { onNavigate?.(); go('atlas', { agent: a }) }
  const tries = (ASK[me.role] || ASK.default).map(s => <button key={s} type="button" disabled={busy} onClick={() => ask(s)}>{s}</button>)
  const chat = <Card className="chat"><div className="msgs">{!log.length && <Empty>Ask about decisions, devices, recalls, work orders, supplies or visits. Add a patient or device id for one record.</Empty>}
    {!log.length && compact && <div className="list try">{tries}</div>}
    {log.map((m, i) => m.me ? <div key={i} className="msg me">{m.text}</div> : m.error ? <Notice key={i} tone="red">{m.error}</Notice> : <div key={i} className="msg"><Answer text={m.text} />{m.note && <small>{m.note}</small>}<div className="row wrap"><Badge tone={m.mode === 'gemini' ? 'blue' : 'grey'}>{m.mode === 'gemini' ? 'Gemini with agent tools' : 'Rules'}</Badge>{[...new Map(m.agents.map(a => [a.agent, a])).values()].map((a, k) => <button key={k} type="button" className="chip" onClick={() => open(a.agent)}>{a.agent} {a.name}</button>)}</div></div>)}{busy && <div className="msg" role="status">Agents are reading your records</div>}<div ref={end} /></div>
    <form className="row" onSubmit={e => { e.preventDefault(); ask(text) }}><input aria-label="Your question" value={text} maxLength={600} onChange={e => setText(e.target.value)} placeholder="Ask a question" /><Btn kind="primary" icon={Send} type="submit" busy={busy} disabled={!text.trim()}>Ask</Btn></form></Card>
  if (compact) return chat
  return <div className="split">{chat}<Card title="Try these" sub="Questions your role can answer"><div className="list try">{tries}</div><p className="foot">Gemini answers with the agents' read-only tools when it is available; otherwise the rules answer and say so.</p></Card></div>
}
