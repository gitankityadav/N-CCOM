import React, { useState } from 'react'
import { Eye, EyeOff, ShieldCheck } from 'lucide-react'
import './command.css'
import { API, errorText, session } from './api'
import { Btn, Notice } from './ui'
import { Mark } from './CommandApp'

export default function SignIn({ onUser, message }) {
  const [login, setLogin] = useState(''), [password, setPassword] = useState(''), [show, setShow] = useState(false)
  const [busy, setBusy] = useState(false), [error, setError] = useState(message || '')
  async function submit(e) {
    e.preventDefault(); setBusy(true); setError('')
    try {
      const res = await fetch(`${API}/api/auth/login`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ login: login.trim(), password }) })
      const body = await res.json().catch(() => null)
      if (!res.ok) throw Error(errorText(body, res.status))
      session.save(body.access_token, body.user); onUser(body.user)
    } catch (err) { setError(err instanceof TypeError ? 'The server cannot be reached. Check that the API is running.' : err.message); setBusy(false) }
  }
  return <div className="cc signin"><section className="pitch"><Mark size={54} /><h1>Care Compass</h1><p>One workspace for patient care, medical devices, service and supply.</p>
    <ul><li>Your role decides which dashboard, records and agents you see.</li><li>Agents recommend. A named person approves.</li><li>Every decision and change is recorded.</li></ul><small>Demonstration system with synthetic records. Not for clinical use.</small></section>
    <form onSubmit={submit}><h2>Sign in</h2><p className="mute">Use your work account. Your dashboard opens automatically.</p>
      <label className="field"><span>User name or email</span><input autoFocus autoComplete="username" value={login} onChange={e => setLogin(e.target.value)} required maxLength={120} /></label>
      <label className="field"><span>Password</span><div className="pw"><input type={show ? 'text' : 'password'} autoComplete="current-password" value={password} onChange={e => setPassword(e.target.value)} required maxLength={200} /><button type="button" aria-label={show ? 'Hide password' : 'Show password'} onClick={() => setShow(!show)}>{show ? <EyeOff size={17} /> : <Eye size={17} />}</button></div></label>
      {error && <Notice tone="red">{error}</Notice>}
      <Btn kind="primary big" type="submit" busy={busy}>Sign in</Btn><p className="mute row"><ShieldCheck size={15} />Demonstration sign-in details come from the person running this demonstration.</p></form></div>
}
