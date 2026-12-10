import { StrictMode, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import './style.css'

function App() {
  const [status, setStatus] = useState('Checking service…')

  useEffect(() => {
    const controller = new AbortController()
    fetch('/api/health', { signal: controller.signal })
      .then((response) => {
        if (!response.ok) throw new Error('Health check failed')
        return response.json()
      })
      .then((body) => setStatus(body.status === 'ok' ? 'Service online' : 'Service unavailable'))
      .catch(() => {
        if (!controller.signal.aborted) setStatus('Service unavailable')
      })
    return () => controller.abort()
  }, [])

  return (
    <main className="mx-auto max-w-3xl px-6 py-20">
      <h1 className="text-3xl font-semibold tracking-tight">Internship Hunter AI</h1>
      <p className="mt-4 text-slate-500 dark:text-slate-400" role="status">{status}</p>
    </main>
  )
}

createRoot(document.getElementById('root')!).render(<StrictMode><App /></StrictMode>)
