import { useEffect, useRef, useState } from 'react'
import { X, Send, Palette, RotateCcw } from 'lucide-react'

const themes = [
  { id:'sage', name:'Sage Green', colors:['#DDEDE2','#A9CDB5','#438565','#245B40'] },
  { id:'ocean', name:'Ocean Blue', colors:['#DCEAF7','#A8CBE9','#4386BC','#245A85'] },
  { id:'lavender', name:'Lavender', colors:['#E9E0F5','#CBB8E7','#9574C2','#684B91'] },
  { id:'warm', name:'Warm Neutral', colors:['#EFE5D5','#DCC6A6','#B58C5B','#80603B'] },
]
const starter = [
  'Summarise the nursing shift handover',
  'Explain how to structure a patient escalation',
  'What should a safe care-plan review include?',
  'Help me understand nursing quality indicators',
]

async function readCopilotResponse(response) {
  if (!(response.headers.get('content-type') || '').includes('application/json')) {
    await response.text()
    throw new Error(`Nursing Copilot returned a non-JSON response (HTTP ${response.status}).`)
  }
  try { return await response.json() }
  catch { throw new Error(`Nursing Copilot returned invalid JSON (HTTP ${response.status}).`) }
}

function copilotError(body) {
  const detail = body?.detail
  if (typeof detail === 'string') return detail
  if (detail && typeof detail === 'object') return detail.error || detail.message || detail.reason || JSON.stringify(detail)
  return body?.error || 'Copilot service is unavailable.'
}

function responseText(value) {
  return typeof value === 'string' ? value : value == null ? '' : JSON.stringify(value, null, 2)
}

function inlineMarkdown(text) {
  return String(text).split(/(\*\*[^*]+\*\*|`[^`]+`)/g).filter(Boolean).map((part,index)=>{
    if(part.startsWith('**')&&part.endsWith('**'))return <strong key={index}>{part.slice(2,-2)}</strong>
    if(part.startsWith('`')&&part.endsWith('`'))return <code key={index}>{part.slice(1,-1)}</code>
    return part
  })
}

function renderMarkdown(value) {
  const lines=String(value||'').split('\n'),blocks=[]
  let list=[],listType=''
  const flush=()=>{if(!list.length)return;const Tag=listType==='ordered'?'ol':'ul';blocks.push(<Tag key={'list-'+blocks.length}>{list.map((line,index)=><li key={index}>{inlineMarkdown(line)}</li>)}</Tag>);list=[];listType=''}
  lines.forEach((line,index)=>{
    const bullet=line.match(/^\s*[-*]\s+(.+)$/),ordered=line.match(/^\s*\d+[.)]\s+(.+)$/)
    if(bullet||ordered){const type=ordered?'ordered':'bullet';if(list.length&&type!==listType)flush();listType=type;list.push((bullet||ordered)[1]);return}
    flush()
    if(!line.trim()){blocks.push(<br key={'br-'+index}/>);return}
    const heading=line.match(/^#{1,3}\s+(.+)$/)
    blocks.push(heading?<strong className="cc-copilot-message-heading" key={'line-'+index}>{inlineMarkdown(heading[1])}</strong>:<span key={'line-'+index}>{inlineMarkdown(line)}</span>)
    if(index<lines.length-1)blocks.push(<br key={'newline-'+index}/>)
  })
  flush()
  return blocks
}

export default function NursingCopilot({ apiBase, apiFetch }) {
  const [open,setOpen]=useState(false)
  const [themeOpen,setThemeOpen]=useState(false)
  const [theme,setTheme]=useState(()=>localStorage.getItem('cc-theme')||'sage')
  const welcome={role:'assistant',content:'Hello. I’m Care Compass Copilot. Ask a question in your own words. I can use records and workflows your signed-in role is allowed to access, and I will identify what evidence I used.'}
  const [messages,setMessages]=useState([welcome])
  const [conversationId,setConversationId]=useState(null)
  const [mode,setMode]=useState('')
  const endRef=useRef(null)
  const [draft,setDraft]=useState('')
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState('')
  useEffect(()=>{
    const openFromApplicationLauncher=()=>setOpen(true)
    window.addEventListener('carecompass-open-nursing-copilot',openFromApplicationLauncher)
    return()=>window.removeEventListener('carecompass-open-nursing-copilot',openFromApplicationLauncher)
  },[])
  useEffect(()=>{document.documentElement.dataset.ccTheme=theme;localStorage.setItem('cc-theme',theme)},[theme])
  useEffect(()=>{endRef.current?.scrollIntoView({behavior:'smooth',block:'end'})},[messages,busy])
  function resetConversation(){setMessages([welcome]);setConversationId(null);setMode('');setError('')}
  async function send(value=draft) {
    const content=value.trim()
    if(!content||busy)return
    const next=[...messages,{role:'user',content}]
    setMessages(next);setDraft('');setBusy(true);setError('')
    try {
      const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),35000)
      let response
      try{response=await apiFetch(`${apiBase}/api/sarah/copilot/chat`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({conversation_id:conversationId,message:content}),signal:controller.signal})}finally{clearTimeout(timer)}
      const body=await readCopilotResponse(response)
      if(!response.ok){if(response.status>=500)setMode('provider_unavailable');if(response.status===404&&conversationId){setConversationId(null);setMessages([welcome]);throw new Error('This Copilot conversation is unavailable or expired. Start a new conversation.')}throw new Error(copilotError(body))}
      if(typeof body.answer!=='string')throw new Error('Copilot returned an invalid answer format.')
      setConversationId(body.conversation_id)
      setMode(body.mode||'')
      setMessages([...next,{role:'assistant',content:responseText(body.answer),tools:body.tools_invoked||[]}].slice(-41))
    } catch(e){if(e.name==='AbortError'||e instanceof TypeError)setMode('provider_unavailable');setError(e.name==='AbortError'?'Copilot did not respond before the timeout. No answer was generated.':e.message||'Unable to reach Care Compass Copilot. No response was generated.');}
    finally{setBusy(false)}
  }
  return <>
    <div className="cc-theme-wrap">
      <button className="cc-theme-trigger" onClick={()=>setThemeOpen(v=>!v)} aria-label="Choose application colour theme" title="Colour themes"><Palette size={20}/></button>
      {themeOpen&&<div className="cc-theme-pop" role="dialog" aria-label="Choose colour theme"><strong>Choose dashboard theme</strong>{themes.map(t=><button className="cc-theme-choice" key={t.id} aria-pressed={theme===t.id} onClick={()=>{setTheme(t.id);setThemeOpen(false)}}><span className="cc-theme-dots">{t.colors.map(c=><i key={c} style={{background:c}}/>)}</span>{t.name}{theme===t.id?' ✓':''}</button>)}</div>}
    </div>
    {open&&<section className="cc-copilot-panel" role="dialog" aria-modal="false" aria-label="Nursing Copilot">
      <header className="cc-copilot-head"><div><strong>Care Compass Copilot</strong><small>{mode==='gemini_with_live_tools'?'Vertex AI · role-scoped live tools':mode==='model_with_live_tools'?'AI connected · role-scoped live tools':mode==='live_data_offline'?'Live data · model not configured':mode==='provider_unavailable'?'Provider unavailable · no answer generated':'Conversational operations assistant'}</small></div><button className="cc-copilot-new" onClick={resetConversation} aria-label="Start a new conversation" title="New conversation"><RotateCcw size={16}/></button><button onClick={()=>setOpen(false)} aria-label="Close Copilot"><X size={19}/></button></header>
      <div className="cc-copilot-messages">{messages.map((m,i)=><div className={'cc-copilot-msg '+(m.role==='user'?'user':'')} key={i}>{renderMarkdown(m.content)}{m.tools?.length>0&&<small className="cc-copilot-tool-note">Used: {m.tools.join(', ')}</small>}</div>)}{busy&&<div className="cc-copilot-msg" role="status">Checking authorised Care Compass records…</div>}<div ref={endRef}/></div>
      {!messages.some(m=>m.role==='user')&&<div className="cc-copilot-prompts">{starter.map(s=><button key={s} onClick={()=>send(s)}>{s}</button>)}</div>}
      {error&&<p className="cc-copilot-disclaimer" role="alert">{error}</p>}
      <p className="cc-copilot-disclaimer">Decision support only. Verify clinical guidance against approved policy and qualified clinical judgement.</p>
      <form className="cc-copilot-form" onSubmit={e=>{e.preventDefault();send()}}><textarea rows="2" value={draft} onChange={e=>setDraft(e.target.value)} onKeyDown={e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();send()}}} placeholder="Ask about authorised nursing or operational records…" aria-label="Message Care Compass Copilot" /><button disabled={busy||!draft.trim()} aria-label="Send message"><Send size={17}/></button></form>
    </section>}
    <div className="cc-floating-stack"><button className="cc-float-launcher" onClick={()=>setOpen(v=>!v)} aria-label="Open Nursing Copilot" aria-expanded={open}><img src="/copilot-nurse.svg" alt="Nursing Copilot"/></button></div>
  </>
}
