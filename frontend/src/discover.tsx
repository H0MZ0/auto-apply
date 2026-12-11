import { Link, useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import { Loading } from './components/loading'
import { ArrowLeft, ArrowUpRight, BriefcaseBusiness, Filter, Globe2, ScanSearch, Search } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { api } from './api'
import { Button } from './components/ui/button'
import { errorText, useMutation, useResource } from './resources'
import type { Application, Eligibility, Listing, Verification } from './types'

export function EligibilityBadge({ status }: { status: Eligibility }) {
  return <span className={`pill ${status === 'eligible' ? 'pill-green' : status === 'review' ? 'pill-amber' : ''}`}>
    {status === 'eligible' ? 'Eligible' : status === 'review' ? 'Needs verification' : 'Excluded'}
  </span>
}

const PAGE_SIZE = 25

export function DiscoverPage({ reviewOnly = false }: { reviewOnly?: boolean }) {
  const [query, setQuery] = useSearchParams()
  const location = useLocation()
  const search = query.get('q') ?? ''
  const [draft, setDraft] = useState(search)
  useEffect(() => setDraft(search), [search, reviewOnly])
  const status = query.get('status') ?? ''
  const rawOffset = Number(query.get('offset'))
  const offset = Number.isSafeInteger(rawOffset) && rawOffset > 0 ? rawOffset : 0
  function update(changes: Record<string, string>) {
    const next = new URLSearchParams(query)
    for (const [key, value] of Object.entries(changes)) {
      if (value) next.set(key, value)
      else next.delete(key)
    }
    setQuery(next, { preventScrollReset: true })
  }
  const params = new URLSearchParams({ q: search, limit: String(PAGE_SIZE), offset: String(offset) })
  if (reviewOnly || status) params.set('status', reviewOnly ? 'review' : status)
  const filters = {bucket:['new','expired','applied'], workplace:['remote','hybrid','onsite'], pay:['paid','unpaid','unknown'],
    source:['greenhouse','lever','lever_eu','ashby','smartrecruiters','smartrecruiters_ma','gmail','manual'],min_score:['60','75','85','90'],months:['4','5','6']}
  if(!reviewOnly) for(const key of Object.keys(filters)) if(query.get(key)) params.set(key,query.get(key)!)
  const boards=useResource<{kind:string;key:string;company:string;enabled:boolean}[]>('/sources')
  const scan=useMutation()
  const internships = useResource<Listing[]>(`/internships?${params}`)

  function applySearch(event: FormEvent) {
    event.preventDefault()
    update({ q: draft.trim(), offset: '' })
  }

  return <section className="panel overflow-hidden p-0">
    <form className="flex flex-col gap-3 border-b border-edge p-4 sm:flex-row sm:items-end" onSubmit={applySearch}>
      <label className="flex-1 text-sm font-medium">
        Search internships
        <div className="relative">
          <Search className="pointer-events-none absolute top-3.5 left-3 size-4 text-muted-ink" aria-hidden />
          <input className="field pl-9" type="search" maxLength={120} value={draft}
            onChange={(event) => setDraft(event.currentTarget.value)} placeholder="Role, company, or location" />
        </div>
      </label>
      {!reviewOnly && <label className="text-sm font-medium">
        Eligibility
        <select className="field" aria-label="Filter by eligibility" value={status}
          onChange={(event) => update({ status: event.currentTarget.value, offset: '' })}>
          <option value="">Eligible and review</option>
          <option value="eligible">Eligible</option>
          <option value="review">Needs verification</option>
          <option value="excluded">Excluded</option>
        </select>
      </label>}
      <Button type="submit" className="min-h-10"><Filter aria-hidden /> Search</Button>
    </form>
    {!reviewOnly && <details className="p-4 border-b border-edge"><summary>Filters and external discovery</summary>
      <div className="grid gap-2 mt-3 sm:grid-cols-3">{Object.entries(filters).map(([key,options]) => <label key={key} className="field-label">{({bucket:'Opportunity group',workplace:'Workplace',pay:'Compensation',source:'Source',min_score:'Minimum fit',months:'Minimum months'} as Record<string,string>)[key]}
        <select className="field" value={query.get(key) ?? ''} onChange={e=>update({[key]:e.target.value,offset:''})}><option value="">All</option>{options.map(o=><option key={o}>{o}</option>)}</select></label>)}</div>
      <form className="flex flex-wrap items-end gap-2 mt-3" onSubmit={e=>{
        e.preventDefault()
        const selected=new FormData(e.currentTarget).get('board')
        void scan.run(async()=>{await api(`/sources/${selected}/scan`,'POST'); internships.reload(); boards.reload()},'Scan completed. Stored results refreshed.')
      }}><label className="field-label">Enabled board<select name="board" required className="field"><option value="">Select a board</option>
        {boards.data?.filter(b=>b.enabled).map(b=><option value={b.kind+'/'+b.key} key={b.kind+'/'+b.key}>{b.company}</option>)}</select></label>
        <Button disabled={scan.busy || !boards.data?.some(b=>b.enabled)}>{scan.busy?'Scanning…':'Scan now'}</Button><Link className="underline" to="/sources">Manage sources</Link></form>
      {scan.error && <p role="alert">{scan.error}</p>}{scan.notice && <p role="status">{scan.notice}</p>}
    </details>}
    {internships.error && <p className="notice-error m-4" role="alert">{internships.error}</p>}
    {internships.loading && <Loading label="Loading internships…" />}
    {internships.data?.length === 0 && <p className="empty px-4">
      {reviewOnly ? 'No internships are waiting for verification.' : <>No internships match these filters. <Link className="underline" to="/sources">Check sources and job alerts</Link>.</>}
    </p>}
    {!!internships.data?.length && <div className="overflow-x-auto">
      <table className="data-table">
        <thead><tr><th scope="col">Internship</th><th scope="col">Location</th><th scope="col">Eligibility</th><th scope="col">Score</th></tr></thead>
        <tbody>{internships.data.map((item) => (
          <tr key={item.id}>
            <td><Link className="font-medium hover:text-indigo-600 dark:hover:text-indigo-300" state={{ reviewOnly, search: location.search }} to={`/discover/${item.id}`}>{item.job.title}</Link>
              <div className="mt-1 text-xs text-muted-ink">{item.job.source.company}</div></td>
            <td className="text-muted-ink">{item.job.workplace === 'remote' ? 'Remote' : item.job.location ?? 'Unverified'}</td>
            <td><EligibilityBadge status={item.match.status} /></td>
            <td className="tabular-nums">{item.match.score}/100</td>
          </tr>
        ))}</tbody>
      </table>
    </div>}
    <div className="flex justify-end gap-2 border-t border-edge p-4">
      <Button variant="outline" disabled={!offset || internships.loading} onClick={() => update({ offset: offset > PAGE_SIZE ? String(offset - PAGE_SIZE) : '' })}>Previous</Button>
      <Button variant="outline" disabled={internships.data?.length !== PAGE_SIZE} onClick={() => update({ offset: String(offset + PAGE_SIZE) })}>Next</Button>
    </div>
  </section>
}

function VerifyForm({ listing, onSave }: { listing: Listing; onSave: (next: Listing) => void }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [saved, setSaved] = useState(false)
  const existing = listing.verification
  async function verify(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    setError('')
    setSaved(false)
    const fields = new FormData(event.currentTarget)
    const value = (key: string) => String(fields.get(key) ?? '').trim()
    const form = {
      source_revision: listing.source_revision,
      evidence_url: value('url'),
      evidence: value('evidence'),
      paid: value('paid') === '' ? null : value('paid') === 'yes',
      duration_months: value('months') ? Number(value('months')) : null,
      workplace: value('workplace') || null,
      location: value('location') || null,
      eligible_countries: value('countries') ? value('countries').toUpperCase().split(/[,\s]+/) : null,
    } as Verification
    try {
      onSave(await api<Listing>(`/internships/${listing.id}/verification`, 'PUT', form))
      setSaved(true)
    } catch (err) {
      setError(errorText(err))
    } finally {
      setBusy(false)
    }
  }
  return <form className="panel space-y-4" onSubmit={verify}>
    <h2 className="section-title">Verify eligibility</h2>
    <label className="field-label">Evidence URL<input name="url" type="url" className="field" required defaultValue={existing?.evidence_url ?? listing.job.url} /></label>
    <label className="field-label">What the source confirms<textarea name="evidence" className="field" required rows={3}
      minLength={8} maxLength={1500} defaultValue={existing?.evidence ?? ''} /></label>
    <div className="grid gap-3 sm:grid-cols-2">
      <label className="field-label">Compensation
        <select className="field" name="paid" defaultValue={existing?.paid == null ? '' : existing.paid ? 'yes' : 'no'}>
          <option value="">Unknown</option><option value="yes">Paid</option><option value="no">Unpaid</option>
        </select>
      </label>
      <label className="field-label">Duration in months<input type="number" className="field" min={1} max={36} name="months" defaultValue={existing?.duration_months ?? ''} /></label>
      <label className="field-label">Workplace
        <select name="workplace" className="field" defaultValue={existing?.workplace ?? listing.job.workplace ?? ''}>
          <option value="">Unknown</option><option value="remote">Remote</option><option value="hybrid">Hybrid</option><option value="onsite">On-site</option>
        </select>
      </label>
      <label className="field-label">Verified city<input name="location" className="field" maxLength={300} defaultValue={existing?.location ?? listing.job.location ?? ''} /></label>
    </div>
    <label className="field-label">Eligible countries for remote work<input className="field" name="countries" placeholder="ISO country codes, e.g. MA"
      defaultValue={existing?.eligible_countries?.join(', ') ?? ''} /></label>
    {error && <p className="notice-error" role="alert">{error}</p>}
    {saved && <p className="text-sm text-muted-ink" role="status">Verification saved.</p>}
    <Button disabled={busy}>{busy ? 'Saving…' : 'Save verification'}</Button>
  </form>
}

export function ListingPage({ id }: { id: string }) {
  const navigate = useNavigate()
  const { state } = useLocation()
  const mounted = useRef(false)
  useEffect(() => {
    mounted.current = true
    return () => { mounted.current = false }
  }, [])
  const fetched = useResource<Listing>(`/internships/${id}`)
  const [updated, setUpdated] = useState<Listing>()
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const listing = updated ?? fetched.data

  async function act(action: 'analyze' | 'apply') {
    setError('')
    setNotice('')
    setBusy(true)
    try {
      if (action === 'analyze') {
        const next = await api<Listing>(`/internships/${id}/analyze`, 'POST')
        setUpdated(next)
        if (!next.match.analysis) setNotice('Deterministic match shown. No free AI analysis was available.')
      } else {
        const application = await api<Application>('/applications', 'POST', { posting_id: Number(id) })
        if (mounted.current) void navigate(`/applications?id=${application.id}`)
      }
    } catch (err) {
      setError(errorText(err))
    } finally {
      setBusy(false)
    }
  }

  if (fetched.error) return <p className="notice-error" role="alert">{fetched.error}</p>
  if (!listing) return <Loading label="Loading internship…" />
  const { job, match } = listing
  return <div className="space-y-4">
    <Button asChild variant="ghost"><Link to={{ pathname: state?.reviewOnly ? '/review' : '/discover', search: state?.search }}>
      <ArrowLeft aria-hidden /> {state?.reviewOnly ? 'Review queue' : 'Discover'}</Link></Button>
    <section className="panel">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div><p className="text-sm text-muted-ink">{job.source.company}</p><h2 className="mt-1 text-xl font-semibold">{job.title}</h2></div>
        <EligibilityBadge status={match.status} />
      </div>
      <div className="mt-4 flex flex-wrap gap-2 text-sm">
        <span className="pill"><Globe2 className="size-3" aria-hidden /> {job.workplace ?? 'Workplace unverified'}{job.location ? ` · ${job.location}` : ''}</span>
        {!job.duration_months && (job.duration_min || job.duration_max) && <span className="pill">{job.duration_min ?? '?'}–{job.duration_max ?? '?'} months</span>}
        {job.duration_months && <span className="pill">{job.duration_months} months</span>}
        {job.paid !== null && <span className="pill">{job.paid ? 'Paid' : 'Unpaid'}</span>}
      </div>
      <div className="mt-4 flex flex-wrap gap-2">
        <Button asChild variant="outline"><a href={job.url} target="_blank" rel="noreferrer">Original listing <ArrowUpRight aria-hidden /></a></Button>
        <Button disabled={busy || match.status === 'excluded'} onClick={() => act('apply')}><BriefcaseBusiness aria-hidden /> Create application draft</Button>
      </div>
      {error && <p className="notice-error mt-3" role="alert">{error}</p>}
      {notice && <p className="mt-3 text-sm text-muted-ink" role="status">{notice}</p>}
    </section>
    <div className="grid gap-4 xl:grid-cols-[1.15fr_1fr]">
      <section className="panel space-y-4">
        <div className="flex items-center justify-between gap-3"><h2 className="section-title">Match explanation</h2><strong className="pill tabular-nums">{match.score}/100</strong></div>
        <dl className="grid grid-cols-2 gap-1 text-sm">{Object.entries(match.factors).map(([name, points]) =>
          <div key={name}>{name}: {points}</div>)}</dl>
        {!!match.reasons.length && <ul className="list-disc space-y-1 pl-4 text-sm text-muted-ink">{match.reasons.map((reason) => <li key={reason}>{reason}</li>)}</ul>}
        <div><h3 className="text-sm font-semibold">Matching skills</h3><p className="mt-1 text-sm text-muted-ink">{match.matching_skills.join(', ') || 'No matching verified skills found.'}</p></div>
        <div><h3 className="text-sm font-semibold">Missing skills</h3><p className="mt-1 text-sm text-muted-ink">{match.missing_skills.join(', ') || 'No missing skills identified.'}</p></div>
        {listing.preparation && <section className="text-sm"><h3 className="section-title">Application readiness</h3>
        <p>{listing.preparation.status.replaceAll('_',' ')} · {listing.preparation.detail}</p>
        {listing.preparation.recipient && <p>{listing.preparation.recipient} · {listing.preparation.published_instruction}</p>}
        {listing.preparation.application_id && <Link className="underline" to={`/applications?id=${listing.preparation.application_id}`}>Open application · {listing.preparation.delivery}</Link>}
      </section>}
      {!!listing.observations?.length && <details className="text-sm"><summary>Source and owner evidence</summary><ul className="space-y-2 mt-2">{listing.observations.map((o,index) => (
        <li key={index}><strong>{o.field}</strong> · {String(o.value)} · {o.method} · {new Date(o.observed_at).toLocaleDateString()}
          {o.conflict && ' · Review conflict'} {o.evidence && <q>{o.evidence}</q>} <a href={o.source_url} className="underline" target="_blank" rel="noreferrer">Source</a></li>))}</ul></details>}
      {match.analysis && <div className="space-y-2 text-sm"><p>{match.analysis.summary}</p>{match.analysis.role_quote && <p>Suggested role · {match.analysis.role} · <q>{match.analysis.role_quote}</q></p>}
          {match.analysis.requirements.map((r, index) => <blockquote key={index}>{r.kind} · “{r.quote}”</blockquote>)}
          <ul className="list-disc pl-4 text-muted-ink">{match.analysis.risks.map((risk) => <li key={risk}>{risk}</li>)}</ul></div>}
        <Button variant="outline" disabled={busy || match.status !== 'eligible'} onClick={() => act('analyze')}><ScanSearch aria-hidden /> Analyze</Button>
      </section>
      <VerifyForm key={listing.source_revision} listing={listing} onSave={setUpdated} />
    </div>
    <section className="panel"><h2 className="section-title">Listing description</h2>
      <p className="mt-4 text-sm leading-relaxed whitespace-pre-wrap [overflow-wrap:anywhere]">{job.description || 'The source did not publish a description.'}</p>
    </section>
  </div>
}
