import { Activity } from 'lucide-react'
import { createContext, useContext, useEffect, useRef, useState } from 'react'
import type { FormEvent, ReactNode } from 'react'
import { useQuery } from '@tanstack/react-query'
import { api, ApiError } from './api'
import { queries, sessionKey, setSession } from './query-client'
import { Button } from './components/ui/button'
import { errorText } from './resources'

const AuthContext = createContext<{ signOut: () => void; error: string } | null>(null)
export function useAuth() {
  const auth = useContext(AuthContext)
  if (!auth) throw new Error('Owner session required')
  return auth
}

export function Brand() {
  return <>
    <span className="grid size-8 shrink-0 place-items-center rounded-lg bg-indigo-600 text-white">
      <Activity className="size-4" aria-hidden />
    </span>
    <span className="truncate text-sm font-semibold tracking-tight">Internship Hunter AI</span>
  </>
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const session = useQuery({
    queryKey: sessionKey, staleTime: 60_000,
    queryFn: async () => {
      try {
        await api('/auth/session')
        return true
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) return false
        throw err
      }
    },
  })
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const channel = useRef<BroadcastChannel | null>(null)
  useEffect(() => {
    const events = typeof BroadcastChannel === 'function' ? new BroadcastChannel('owner-session') : null
    channel.current = events
    if (events) events.onmessage = ({ data }) => { if (data === 'logout') setSession(false) }
    const restored = (event: PageTransitionEvent) => {
      if (event.persisted) void queries.resetQueries({ queryKey: sessionKey })
    }
    window.addEventListener('pageshow', restored)
    return () => {
      events?.close()
      window.removeEventListener('pageshow', restored)
    }
  }, [])

  async function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    setError('')
    const password = new FormData(event.currentTarget).get('password')
    try {
      await api('/auth/login', 'POST', { password })
      setSession(true)
    } catch (err) {
      setError(errorText(err))
    } finally {
      setBusy(false)
    }
  }

  async function signOut() {
    setError('')
    try {
      await api('/auth/logout', 'POST')
      setSession(false)
      channel.current?.postMessage('logout')
    } catch (err) {
      setError(errorText(err))
    }
  }

  if (!session.data) return <main className="grid min-h-screen place-items-center p-5">
    <section className="panel w-full max-w-sm">
      <h1 className="flex items-center gap-2.5"><Brand /></h1>
      {(error || session.error) && <p className="notice-error mt-4" role="alert">{error || errorText(session.error)}</p>}
      {session.isPending ? <p className="mt-6 text-sm text-muted-ink" role="status">Checking session…</p> :
        <form className="mt-7 space-y-4" onSubmit={signIn}>
          <label className="block text-sm font-medium">Owner password
            <input className="field" name="password" type="password" autoComplete="current-password" maxLength={256} required />
          </label>
          <Button className="w-full" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</Button>
        </form>}
    </section>
  </main>

  return <AuthContext.Provider value={{ signOut, error }}>{children}</AuthContext.Provider>
}
