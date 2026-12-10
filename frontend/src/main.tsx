import { StrictMode, useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { createRoot } from 'react-dom/client'
import { api, ApiError } from './api'
import './style.css'

type Listing = { id: number; job: { title: string; source: { company: string } }; match: { score: number; status: string } }
type Application = { id: number; title: string; company: string; status: string }
type Dashboard = { jobs: Listing[]; applications: Application[] }

function App() {
  const [authenticated, setAuthenticated] = useState<boolean | null>(null)
  const [dashboard, setDashboard] = useState<Dashboard | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    api('/auth/session').then(() => setAuthenticated(true)).catch((err) => {
      if (!(err instanceof ApiError && err.status === 401)) setError(err.message)
      setAuthenticated(false)
    })
  }, [])

  useEffect(() => {
    if (!authenticated) return
    Promise.all([api<Listing[]>('/internships?limit=5'), api<Application[]>('/applications?limit=5')])
      .then(([jobs, applications]) => setDashboard({ jobs, applications }))
      .catch((err) => setError(err.message))
  }, [authenticated])

  async function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    setError('')
    const password = new FormData(event.currentTarget).get('password')
    try {
      await api('/auth/login', 'POST', { password })
      setAuthenticated(true)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Sign-in failed')
    } finally {
      setBusy(false)
    }
  }

  async function signOut() {
    try {
      await api('/auth/logout', 'POST')
      setDashboard(null)
      setAuthenticated(false)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Sign-out failed')
    }
  }

  return (
    <main className="mx-auto max-w-5xl px-6 py-14">
      <header className="flex items-center justify-between gap-4">
        <h1 className="text-3xl font-semibold tracking-tight">Internship Hunter AI</h1>
        {authenticated && <button className="button-secondary" onClick={signOut}>Sign out</button>}
      </header>
      {error && <p className="mt-4 text-red-700 dark:text-red-300" role="alert">{error}</p>}
      {authenticated === null && <p className="mt-8" role="status">Checking session…</p>}
      {authenticated === false && (
        <form className="my-8 max-w-sm space-y-4" onSubmit={signIn}>
          <label className="block">
            <span className="text-sm font-medium">Owner password</span>
            <input className="field" name="password" type="password" autoComplete="current-password" maxLength={256} required />
          </label>
          <button className="button-primary" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</button>
        </form>
      )}
      {authenticated && (
        <div className="mt-10 grid gap-6 sm:grid-cols-2">
          <section className="panel">
            <h2 className="font-semibold">Recent matches</h2>
            {dashboard === null ? <p role="status">Loading internships…</p> :
              dashboard.jobs.length === 0 ? <p>No internships discovered yet.</p> :
              <ul className="divide-y divide-slate-200 dark:divide-slate-800">{dashboard.jobs.map((entry) => (
                <li key={entry.id} className="py-3">
                  <div className="font-medium">{entry.job.title}</div>
                  <div className="text-sm text-slate-500">{entry.job.source.company} · {entry.match.score}/100</div>
                </li>
              ))}</ul>}
          </section>
          <section className="panel">
            <h2 className="font-semibold">Recent applications</h2>
            {dashboard === null ? <p role="status">Loading applications…</p> :
              dashboard.applications.length === 0 ? <p>No applications yet.</p> :
              <ul className="divide-y divide-slate-200 dark:divide-slate-800">{dashboard.applications.map((entry) => (
                <li key={entry.id} className="py-3">
                  <div className="font-medium">{entry.title}</div>
                  <div className="text-sm text-slate-500">{entry.company} · {entry.status.replaceAll('_', ' ')}</div>
                </li>
              ))}</ul>}
          </section>
        </div>
      )}
    </main>
  )
}

createRoot(document.getElementById('root')!).render(<StrictMode><App /></StrictMode>)
