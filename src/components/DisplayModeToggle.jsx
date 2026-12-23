import { useEffect, useState } from 'react'
import { Moon, Sun } from 'lucide-react'

export default function DisplayModeToggle() {
  const [mode, setMode] = useState(() => localStorage.getItem('cc-display-mode') || 'light')

  useEffect(() => {
    document.documentElement.dataset.ccMode = mode
    document.documentElement.style.colorScheme = mode
    localStorage.setItem('cc-display-mode', mode)
  }, [mode])

  const next = mode === 'light' ? 'dark' : 'light'
  return (
    <button className="icon-button cc-mode-toggle" type="button"
      onClick={() => setMode(next)} aria-label={`Switch to ${next} mode`}
      title={`Switch to ${next} mode`} aria-pressed={mode === 'dark'}>
      {mode === 'light' ? <Moon size={18}/> : <Sun size={18}/>}
      <span>{mode === 'light' ? 'Dark mode' : 'Light mode'}</span>
    </button>
  )
}
