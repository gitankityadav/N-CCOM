import React, { Suspense, lazy, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import '@fontsource/inter/400.css'
import '@fontsource/inter/500.css'
import '@fontsource/inter/600.css'
import '@fontsource/inter/700.css'
import SignIn from './command/SignIn'
import CommandApp from './command/CommandApp'
import { call, session } from './command/api'
import policy from '../shared/access-policy.json'

// The original application stays available for its own roles, the bedside device pages and the classic view.
const Classic = lazy(() => import('./App'))
const commandRoles = policy.capabilities.command_center
const devicePage = ['/patient', '/iot-device'].includes(window.location.pathname)

// Switching reloads the page, so the two design systems never share one document.
const classic = sessionStorage.getItem('cc-classic') === '1'
const showClassic = on => { if (on) sessionStorage.setItem('cc-classic', '1'); else sessionStorage.removeItem('cc-classic'); window.location.assign(window.location.pathname) }

function Root() {
  const [user, setUser] = useState(() => session.token() ? session.user() : null)
  const [message, setMessage] = useState('')
  useEffect(() => {
    const f = () => { session.clear(); setUser(null); setMessage('Your session ended. Sign in again.') }
    window.addEventListener('care-compass-session-invalid', f)
    return () => window.removeEventListener('care-compass-session-invalid', f)
  }, [])
  const signOut = async () => { await call('/api/auth/logout', { method: 'POST', timeout: 4000 }).catch(() => { }); session.clear(); window.location.hash = ''; setMessage(''); if (classic) { showClassic(false); return } setUser(null) }
  const loading = <p style={{ padding: 24 }}>Loading</p>
  if (devicePage) return <Suspense fallback={loading}><Classic /></Suspense>
  if (!user) return <SignIn onUser={setUser} message={message} key={message} />
  if (classic || !commandRoles.includes(user.role)) return <Suspense fallback={loading}><Classic onSignOut={signOut} onBack={commandRoles.includes(user.role) ? () => showClassic(false) : undefined} /></Suspense>
  return <CommandApp onSignOut={signOut} onClassic={['Head Nurse', 'Administrator'].includes(user.role) ? () => showClassic(true) : undefined} />
}

createRoot(document.getElementById('root')).render(<React.StrictMode><Root /></React.StrictMode>)
