import React, { useState } from 'react'
import { ChevronRight, Eye, EyeOff, ShieldCheck } from 'lucide-react'
import './command.css'
import { API, errorText, session } from './api'
import { Btn, Notice } from './ui'
import BrandLogo from '../components/BrandLogo'

// Decorative compass dial behind the sign-in card. Colours come from the sign-in tokens in command.css.
const ticks = Array.from({ length: 72 }, (_, i) => i)
const Dial = () => <svg className="dial" viewBox="-200 -200 400 400" aria-hidden="true">
  <g className="d-turn"><circle r="184" className="d-ring" />{ticks.map(i => <line key={i} x1="0" y1={i % 6 ? -178 : -188} x2="0" y2="-170" transform={`rotate(${i * 5})`} className={i % 6 ? 'd-tick' : 'd-tick major'} />)}</g>
  <circle r="146" className="d-dash" />
  <g className="d-orbit"><circle r="108" className="d-faint" /><circle r="4" cy="-108" className="d-dot" /></g>
  {[['N', 0, -152], ['E', 156, 8], ['S', 0, 166], ['W', -156, 8]].map(([t, x, y]) => <text key={t} x={x} y={y} textAnchor="middle">{t}</text>)}
</svg>
const ecg = 'M0 30 H46 L56 30 L64 8 L76 54 L86 30 H150 L160 30 L168 14 L180 46 L188 30 H260 L270 30 L278 6 L290 56 L300 30 H360'
const Ecg = () => <svg className="ecg" viewBox="0 0 360 60" preserveAspectRatio="none" aria-hidden="true">
  <defs><linearGradient id="signin-ecg" x1="0" x2="1"><stop offset="0" stopColor="var(--brand)" stopOpacity="0" /><stop offset=".3" stopColor="var(--brand-deep)" /><stop offset=".75" stopColor="var(--brand)" /><stop offset="1" stopColor="var(--brand)" stopOpacity="0" /></linearGradient></defs>
  <path d={ecg} stroke="url(#signin-ecg)" />
</svg>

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
  return <div className="cc signin"><Dial />
    <div className="stack">
      <form onSubmit={submit}>
        <BrandLogo className="logo" />
        <p className="eyebrow">Tata Consultancy Services · Healthcare GIS Command Center</p>
        <h1>Care Compass</h1>
        <Ecg />
        <p className="lede">Unified operational intelligence for connected care networks.</p>
        <label className="field"><span>User name or email</span><input autoFocus autoComplete="username" placeholder="Enter your user name or email" value={login} onChange={e => setLogin(e.target.value)} required maxLength={120} /></label>
        <label className="field"><span>Password</span><div className="pw"><input type={show ? 'text' : 'password'} autoComplete="current-password" placeholder="Enter your password" value={password} onChange={e => setPassword(e.target.value)} required maxLength={200} /><button type="button" aria-label={show ? 'Hide password' : 'Show password'} onClick={() => setShow(!show)}>{show ? <EyeOff size={17} /> : <Eye size={17} />}</button></div></label>
        <p className="eyebrow role"><ShieldCheck size={14} />Role is linked to your account</p>
        {error && <Notice tone="red">{error}</Notice>}
        <Btn kind="primary big" type="submit" busy={busy}>Sign in to command centre<ChevronRight size={17} /></Btn>
        <p className="foot"><span>Demonstration system with synthetic records. Not for clinical use.</span><span>Sign-in details come from the person running this demonstration.</span></p>
      </form>
      <ul className="points"><li>Your role decides which dashboard, records and agents you see</li><li>Agents recommend. A named person approves</li><li>Every decision and change is recorded</li></ul>
    </div></div>
}
