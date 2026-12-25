import { useCallback, useEffect, useRef, useState } from 'react'

const configured = import.meta.env.VITE_API_URL
/** "same-origin": the API is reached through the site's own address (the server proxies /api). */
export const API = configured === 'same-origin' ? (typeof window === 'undefined' ? '' : window.location.origin) : configured
const read = key => { try { return localStorage.getItem(key) } catch { return null } }

export const session = {
  token: () => read('cc-token'),
  user: () => { try { return JSON.parse(read('cc-user') || 'null') } catch { return null } },
  save(token, user) { localStorage.setItem('cc-token', token); localStorage.setItem('cc-user', JSON.stringify(user)) },
  clear() { ['cc-token', 'cc-user', 'cc-data'].forEach(k => localStorage.removeItem(k)) },
}

export class ApiError extends Error {
  constructor(message, status) { super(message); this.status = status }
}

export function errorText(body, status) {
  const d = body?.detail ?? body
  if (Array.isArray(d)) return 'Check the values you entered.'
  return (typeof d === 'string' ? d : d?.message || d?.error) || `The request failed (${status}).`
}

/** One authenticated request. A 401 ends the session everywhere. */
export async function call(path, { method = 'GET', body, timeout = 60000, raw } = {}) {
  const control = new AbortController()
  const timer = setTimeout(() => control.abort(), timeout)
  const token = session.token()
  let res
  try {
    res = await fetch(`${API}${path.startsWith('/api') ? path : `/api/command${path}`}`, {
      method, signal: control.signal, cache: 'no-store',
      headers: { ...(token && { Authorization: `Bearer ${token}` }), ...(body !== undefined && { 'Content-Type': 'application/json' }) },
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch (e) {
    throw new ApiError(e.name === 'AbortError' ? 'The server took too long to answer.' : 'The server cannot be reached. Check that the API is running.', 0)
  } finally { clearTimeout(timer) }
  if (raw && res.ok) return res
  const data = await res.json().catch(() => null)
  if (res.status === 401 && token) window.dispatchEvent(new Event('care-compass-session-invalid'))
  if (!res.ok) throw new ApiError(errorText(data, res.status), res.status)
  return data
}
export const post = (path, body = {}) => call(path, { method: 'POST', body })

/** POST, then hand each newline-delimited JSON event to onEvent as it arrives (used for Sarah's live progress). */
export async function stream(path, body, onEvent) {
  const res = await call(path, { method: 'POST', body, raw: true })
  const reader = res.body.getReader(), decoder = new TextDecoder()
  let buffer = ''
  const flush = line => { if (line.trim()) onEvent(JSON.parse(line)) }
  for (;;) {
    const { value, done } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    let i
    while ((i = buffer.indexOf('\n')) >= 0) { flush(buffer.slice(0, i)); buffer = buffer.slice(i + 1) }
  }
  flush(buffer + decoder.decode())
}

/** Load a path, keep the last good value while refreshing, and poll only while the tab is visible. */
export function useApi(path, { poll } = {}) {
  const [state, set] = useState({ data: null, error: null, loading: true })
  const latest = useRef(0)
  const load = useCallback(async () => {
    if (!path) return
    const id = ++latest.current
    try {
      const data = await call(path)
      if (id === latest.current) set({ data, error: null, loading: false, path })
    } catch (error) {
      if (id === latest.current) set(s => ({ data: s.path === path ? s.data : null, error, loading: false, path }))
    }
  }, [path])
  useEffect(() => { set(s => ({ ...s, loading: true })); load(); return () => { latest.current++ } }, [load])
  useEffect(() => {
    if (!poll) return
    const t = setInterval(() => { if (!document.hidden) load() }, poll)
    return () => clearInterval(t)
  }, [load, poll])
  return { ...state, reload: load }
}

export const query = o => { const q = new URLSearchParams(Object.entries(o).filter(([, v]) => v !== undefined && v !== null && v !== '' && v !== false)); return q.size ? `?${q}` : '' }

/* Dates are shown in the viewer's own time zone. */
export const time = v => v ? new Date(v).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : '–'
export const day = v => v ? new Date(v).toLocaleDateString([], { day: 'numeric', month: 'short' }) : '–'
export const when = v => v ? `${day(v)}, ${time(v)}` : '–'
export function ago(v) {
  const s = Math.round((Date.now() - new Date(v)) / 1000)
  return s < 60 ? 'just now' : s < 3600 ? `${Math.floor(s / 60)} min ago` : s < 86400 ? `${Math.floor(s / 3600)} h ago` : `${Math.floor(s / 86400)} d ago`
}
export const ms = v => v == null ? '–' : v < 1000 ? `${v} ms` : `${(v / 1000).toFixed(1)} s`
export const mins = m => m == null ? '–' : m < 0 ? `${hm(-m)} late` : `${hm(m)} left`
const hm = m => m < 60 ? `${Math.round(m)} min` : m < 2880 ? `${Math.floor(m / 60)} h ${Math.round(m % 60)} min` : `${Math.floor(m / 1440)} days`
export const words = s => { const t = String(s ?? '').replace(/[_-]+/g, ' ').toLowerCase(); return t.charAt(0).toUpperCase() + t.slice(1) }
export const num = n => n == null ? '–' : Number(n).toLocaleString()
