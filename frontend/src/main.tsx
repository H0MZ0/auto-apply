import { LayoutDashboard, LogOut, Moon, Sun, Search, ClipboardCheck, BriefcaseBusiness, Inbox, FileText, UserRound, RadioTower, Workflow, Settings, ListChecks } from 'lucide-react'
import { StrictMode, useLayoutEffect, useRef, useState } from 'react'
import { createBrowserRouter, Link, NavLink, Outlet, RouterProvider, ScrollRestoration, useLocation, useMatches, useParams } from 'react-router-dom'
import { QueryClientProvider } from '@tanstack/react-query'
import { AuthProvider, Brand, useAuth } from './auth'
import { queries } from './query-client'
import { createRoot } from 'react-dom/client'
import { ApplicationsPage } from './applications'
import { InboxPage } from './inbox'
import { ProfilePage } from './profile'
import { StudioPage } from './studio'
import { AutomationPage, LogsPage, SettingsPage, SourcesPage } from './settings'
import { Button } from './components/ui/button'
import { DiscoverPage, ListingPage } from './discover'
import { OverviewPage } from './overview'

const pages = [
  { path: '/', label: 'Overview', icon: LayoutDashboard, element: <OverviewPage /> },
  { path: '/discover', label: 'Discover', icon: Search, element: <DiscoverPage /> },
  { path: '/review', label: 'Review queue', icon: ClipboardCheck, element: <DiscoverPage reviewOnly /> },
  { path: '/applications', label: 'Applications', icon: BriefcaseBusiness, element: <ApplicationsPage /> },
  { path: '/inbox', label: 'Inbox', icon: Inbox, element: <InboxPage /> },
  { path: '/studio', label: 'CV Studio', icon: FileText, element: <StudioPage /> },
  { path: '/profile', label: 'Candidate profile', icon: UserRound, element: <ProfilePage /> },
  { path: '/sources', label: 'Sources', icon: RadioTower, element: <SourcesPage /> },
  { path: '/automation', label: 'Automation', icon: Workflow, element: <AutomationPage /> },
  { path: '/settings', label: 'Settings', icon: Settings, element: <SettingsPage /> },
  { path: '/logs', label: 'System logs', icon: ListChecks, element: <LogsPage /> },
]

function PageShell() {
  const { signOut, error } = useAuth()
  const { pathname, search } = useLocation()
  const matches = useMatches()
  const title = String(matches.at(-1)?.handle)
  const [dark, setDark] = useState(() => document.documentElement.classList.contains('dark'))
  const searches = useRef(new Map<string, string>())
  useLayoutEffect(() => {
    if (['/discover', '/review', '/applications'].includes(pathname)) {
      searches.current.set(pathname, search)
    }
  }, [pathname, search])
  function toggleTheme() {
    document.documentElement.classList.toggle('dark', !dark)
    try { localStorage.setItem('internship-theme', dark ? 'light' : 'dark') } catch { /* Storage may be disabled. */ }
    setDark(!dark)
  }
  const ThemeIcon = dark ? Sun : Moon
  return <div className="min-h-screen lg:grid lg:grid-cols-[224px_minmax(0,1fr)]">
    <aside className="border-b border-edge bg-panel lg:sticky lg:top-0 lg:max-h-dvh lg:min-h-dvh lg:self-start lg:overflow-y-auto lg:border-r lg:border-b-0">
      <Link to="/" className="flex items-center gap-2.5 px-5 py-4"><Brand /></Link>
      <nav aria-label="Workspace" className="flex gap-1 overflow-x-auto px-3 pb-3 lg:block lg:space-y-1">
        {pages.map(({ path, label, icon: Icon }) => <NavLink key={path}
          to={{ pathname: path, search: pathname === path ? search : searches.current.get(path) }}
          end={path !== '/discover'}
          className="nav-link"><Icon className="size-4 shrink-0" aria-hidden />{label}</NavLink>)}
      </nav>
    </aside>
    <div className="min-w-0">
      <header className="flex min-h-16 items-center justify-between gap-4 border-b border-edge bg-panel px-5 lg:px-8">
        <nav aria-label="Breadcrumb" className="truncate text-sm text-muted-ink">Workspace <span aria-hidden>/</span>{' '}
          {title === 'Internship details' && <><Link to={{ pathname: '/discover', search: searches.current.get('/discover') }}>Discover</Link> <span aria-hidden>/</span>{' '}</>}
          <strong aria-current="page" className="font-medium text-ink">{title}</strong>
        </nav>
        <div className="flex shrink-0 items-center gap-2">
          <Button variant="ghost" aria-label={dark ? 'Switch to light mode' : 'Switch to dark mode'} onClick={toggleTheme}><ThemeIcon aria-hidden /></Button>
          <Button variant="outline" onClick={signOut}><LogOut aria-hidden /> Sign out</Button>
        </div>
      </header>
      <main className="mx-auto max-w-7xl px-5 pt-7 pb-12 lg:px-8">
        <h1 className="mb-6 text-2xl font-semibold tracking-tight md:text-3xl">{title}</h1>
        {error && <p className="notice-error mb-4" role="alert">{error}</p>}
        <Outlet />
      </main>
      <ScrollRestoration />
    </div>
  </div>
}

function ListingRoute() {
  const { id } = useParams()
  return id && /^\d+$/.test(id) ? <ListingPage key={id} id={id} /> : <p>Internship not found.</p>
}

const router = createBrowserRouter([{
  element: <PageShell />,
  children: [
    ...pages.map(({ path, label, element }) => ({ path, handle: label, element })),
    { path: '/discover/:id', handle: 'Internship details', element: <ListingRoute /> },
    { path: '*', handle: 'Page not found', element: <Link to="/">Return to Overview</Link> },
  ],
}])

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queries}>
      <AuthProvider><RouterProvider router={router} /></AuthProvider>
    </QueryClientProvider>
  </StrictMode>,
)
