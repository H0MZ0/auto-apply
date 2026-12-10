import { Activity, LayoutDashboard, LogOut, Moon, Sun, Search, ClipboardCheck, BriefcaseBusiness, Inbox, FileText, UserRound, RadioTower, Workflow, Settings, ListChecks } from 'lucide-react'
import { StrictMode, useEffect, useState } from 'react'
import type { FormEvent, ReactNode } from 'react'
import { createRoot } from 'react-dom/client'
import { ApplicationsPage } from './applications'
import { InboxPage } from './inbox'
import { ProfilePage } from './profile'
import { StudioPage } from './studio'
import { AutomationPage, LogsPage, SettingsPage, SourcesPage } from './settings'
import { api, ApiError } from './api'
import { Button } from './components/ui/button'
import { DiscoverPage, ListingPage } from './discover'
import { OverviewPage } from './overview'
import { errorText } from './resources'
import './style.css'

function useTheme() {
  const [dark, setDark] = useState(() => {
    const saved = localStorage.getItem('internship-theme')
    return saved ? saved === 'dark' : matchMedia('(prefers-color-scheme: dark)').matches
  })
  useEffect(() => {
    document.documentElement.classList.toggle('dark', dark)
    localStorage.setItem('internship-theme', dark ? 'dark' : 'light')
  }, [dark])
  return { dark, toggleTheme: () => setDark((current) => !current) }
}

function Brand() {
  return <>
    <span className="grid size-8 shrink-0 place-items-center rounded-lg bg-indigo-600 text-white">
      <Activity className="size-4" aria-hidden />
    </span>
    <span className="truncate text-sm font-semibold tracking-tight">Internship Hunter AI</span>
  </>
}

const pages = [
  { path: '/', label: 'Overview', icon: LayoutDashboard, render: () => <OverviewPage /> },
  { path: '/discover', label: 'Discover', icon: Search, render: () => <DiscoverPage /> },
  { path: '/review', label: 'Review queue', icon: ClipboardCheck, render: () => <DiscoverPage reviewOnly /> },
  { path: '/applications', label: 'Applications', icon: BriefcaseBusiness, render: () => <ApplicationsPage /> },
  { path: '/inbox', label: 'Inbox', icon: Inbox, render: () => <InboxPage /> },
  { path: '/studio', label: 'CV Studio', icon: FileText, render: () => <StudioPage /> },
  { path: '/profile', label: 'Candidate profile', icon: UserRound, render: () => <ProfilePage /> },
  { path: '/sources', label: 'Sources', icon: RadioTower, render: () => <SourcesPage /> },
  { path: '/automation', label: 'Automation', icon: Workflow, render: () => <AutomationPage /> },
  { path: '/settings', label: 'Settings', icon: Settings, render: () => <SettingsPage /> },
  { path: '/logs', label: 'System logs', icon: ListChecks, render: () => <LogsPage /> },
]

function PageShell({ children, title, dark, toggleTheme, signOut }: {
  children: ReactNode; title: string; dark: boolean; toggleTheme: () => void; signOut: () => void
}) {
  const ThemeIcon = dark ? Sun : Moon
  return <div className="min-h-screen lg:grid lg:grid-cols-[224px_minmax(0,1fr)]">
    <aside className="border-b border-edge bg-panel lg:min-h-screen lg:border-r lg:border-b-0">
      <a href="/" className="flex items-center gap-2.5 px-5 py-4"><Brand /></a>
      <nav aria-label="Workspace" className="flex gap-1 overflow-x-auto px-3 pb-3 lg:block lg:space-y-1">
        {pages.map(({ path, label, icon: Icon }) => <a key={path} href={path}
          aria-current={window.location.pathname === path ? 'page' : undefined}
          className="nav-link"><Icon className="size-4 shrink-0" aria-hidden />{label}</a>)}
      </nav>
    </aside>
    <div className="min-w-0">
      <header className="flex min-h-16 items-center justify-between gap-4 border-b border-edge bg-panel px-5 lg:px-8">
        <p className="truncate text-sm text-muted-ink">Workspace <span aria-hidden>/</span> <strong className="font-medium text-ink">{title}</strong></p>
        <div className="flex shrink-0 items-center gap-2">
          <Button variant="ghost" aria-label={dark ? 'Switch to light mode' : 'Switch to dark mode'} onClick={toggleTheme}><ThemeIcon aria-hidden /></Button>
          <Button variant="outline" onClick={signOut}><LogOut aria-hidden /> Sign out</Button>
        </div>
      </header>
      <main className="mx-auto max-w-7xl px-5 pt-7 pb-12 lg:px-8">
        <h1 className="mb-6 text-2xl font-semibold tracking-tight md:text-3xl">{title}</h1>
        {children}
      </main>
    </div>
  </div>
}

function App() {
  const [authenticated, setAuthenticated] = useState<boolean | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const theme = useTheme()

  useEffect(() => {
    api('/auth/session').then(() => setAuthenticated(true)).catch((err) => {
      if (!(err instanceof ApiError && err.status === 401)) setError(errorText(err))
      setAuthenticated(false)
    })
  }, [])

  async function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    setError('')
    const password = new FormData(event.currentTarget).get('password')
    try {
      await api('/auth/login', 'POST', { password })
      setAuthenticated(true)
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
      setAuthenticated(false)
    } catch (err) {
      setError(errorText(err))
    }
  }

  if (!authenticated) return <main className="grid min-h-screen place-items-center p-5">
    <section className="panel w-full max-w-sm">
      <h1 className="flex items-center gap-2.5"><Brand /></h1>
      {error && <p className="notice-error mt-4" role="alert">{error}</p>}
      {authenticated === null ? <p className="mt-6 text-sm text-muted-ink" role="status">Checking session…</p> :
        <form className="mt-7 space-y-4" onSubmit={signIn}>
          <label className="block text-sm font-medium">Owner password
            <input className="field" name="password" type="password" autoComplete="current-password" maxLength={256} required />
          </label>
          <Button className="w-full" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</Button>
        </form>}
    </section>
  </main>

  const posting = window.location.pathname.match(/^\/discover\/(\d+)$/)
  const active = posting
    ? { label: 'Internship details', render: () => <ListingPage id={posting[1]} /> }
    : pages.find((item) => item.path === window.location.pathname) ?? pages[0]
  return <PageShell title={active.label} {...theme} signOut={signOut}>
    {error && <p className="notice-error mb-4" role="alert">{error}</p>}
    {active.render()}
  </PageShell>
}

createRoot(document.getElementById('root')!).render(<StrictMode><App /></StrictMode>)
