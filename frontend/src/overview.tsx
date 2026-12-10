import { Link } from 'react-router-dom'
import { Loading } from './components/loading'
import { ArrowRight, BriefcaseBusiness, CalendarCheck, ClipboardCheck, Globe2, Search } from 'lucide-react'
import { useResource } from './resources'
import { type Listing, statusName } from './types'

type Overview = {
  eligible: number
  review: number
  new_this_week: number
  applications: Record<string, number>
  worker_healthy: boolean
  paused: boolean
  preparation_enabled: boolean
  active_sources: number
  healthy_sources: number
  last_scan: string | null
  preparation: Record<string,number>
  outcomes: Record<string,number>
  recent: Listing[]
}

export function OverviewPage() {
  const { data, error, loading } = useResource<Overview>('/overview')
  if (error) return <p role="alert" className="notice-error">{error}</p>
  if (loading || !data) return <Loading label="Loading overview…" />
  const total = Object.values(data.applications).reduce((a, b) => a + b, 0)
  const metrics = [
    { label: 'Eligible internships', value: data.eligible, icon: BriefcaseBusiness },
    { label: 'Needs verification', value: data.review, icon: ClipboardCheck },
    { label: 'Discovered this week', value: data.new_this_week, icon: Search },
    { label: 'Interviews', value: data.applications.interview ?? 0, icon: CalendarCheck },
  ]
  return (
    <div className="space-y-7">
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {metrics.map(({ label, value, icon: Icon }) => <section className="panel" key={label}>
          <div className="flex items-center justify-between gap-3">
            <h2 className="text-sm font-medium text-muted-ink">{label}</h2>
            <Icon className="size-4 shrink-0 text-muted-ink" aria-hidden />
          </div>
          <p className="mt-3 text-3xl font-semibold tracking-tight tabular-nums">{value}</p>
        </section>)}
      </div>
      <div className="grid gap-4 xl:grid-cols-[1.7fr_1fr]">
        <section className="panel">
          <h2 className="section-title">Highest-ranked matches</h2>
          {data.recent.length === 0 ? <p className="empty">No internships have been discovered.</p> :
            <ul className="mt-3 divide-y divide-edge">{data.recent.map((item) => (
              <li className="flex items-center justify-between gap-4 py-3" key={item.id}>
                <div className="min-w-0">
                  <Link className="block truncate text-sm font-medium hover:text-indigo-600" to={`/discover/${item.id}`}>{item.job.title}</Link>
                  <p className="mt-1 flex items-center gap-1.5 text-xs text-muted-ink">
                    {item.job.source.company}
                    {item.job.workplace === 'remote' && <><Globe2 className="size-3" aria-hidden /> Remote</>}
                  </p>
                </div>
                <span className="pill tabular-nums">{item.match.score}/100</span>
              </li>
            ))}</ul>}
        </section>
        <section className="panel">
          <h2 className="section-title">Application pipeline</h2>
          <p className="mt-1 text-sm text-muted-ink">{total === 1 ? '1 tracked application' : `${total} tracked applications`}</p>
          {total === 0 ? <p className="empty">No applications in your pipeline.</p> :
            <ul className="mt-4 space-y-4">{Object.entries(data.applications).map(([status, count]) => (
              <li key={status}>
                <div className="mb-1 flex justify-between text-xs">
                  <span className="capitalize">{statusName(status)}</span><span className="tabular-nums">{count}</span>
                </div>
                <progress className="progress-bar" aria-label={`${statusName(status)} applications`} value={count} max={total} />
              </li>
            ))}</ul>}
        </section>
      </div>
      <section className="panel flex items-center justify-between gap-4">
        <div>
          <h2 className="section-title">Agent status</h2>
          <p className="text-sm">{data.healthy_sources} of {data.active_sources} enabled sources have a successful scan in the last day. <Link className="underline" to="/sources">Manage sources</Link></p>
          {data.last_scan && <p className="text-sm">Last successful scan {new Date(data.last_scan).toLocaleString()}</p>}
          <p className="text-sm">Preparation {data.preparation_enabled ? 'enabled' : 'disabled'} · {data.preparation?.blocked ?? 0} blocked · {data.preparation?.auto_ready ?? 0} marked auto-ready · {data.outcomes?.acknowledgment ?? 0} acknowledged</p>
          <p className="mt-1 text-sm text-muted-ink">{data.worker_healthy ? 'Checking configured sources on schedule' : 'Worker heartbeat unavailable'}</p>
        </div>
        <span className={data.worker_healthy ? 'pill pill-green' : 'pill pill-amber'}>
          <ArrowRight className="size-3" aria-hidden />{data.paused ? 'Delivery paused' : data.worker_healthy && data.healthy_sources ? 'Running' : 'Needs attention'}
        </span>
      </section>
    </div>
  )
}
