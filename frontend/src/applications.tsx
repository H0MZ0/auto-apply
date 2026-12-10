import { Link, useSearchParams } from 'react-router-dom'
import { Loading } from './components/loading'
import { ArrowUpRight, ClipboardCheck, Mail, PencilLine } from 'lucide-react'
import { useState } from 'react'
import { api } from './api'
import { Button } from './components/ui/button'
import { EmployerForm } from './employer-form'
import { useMutation, useResource } from './resources'
import { localDate, statusName, type Application, type DocumentVersion } from './types'

const lanes = [
  { label: 'Preparation', states: ['draft', 'dry_run'] },
  { label: 'Owner review', states: ['pending_review'] },
  { label: 'Approved', states: ['approved'] },
  { label: 'Sending', states: ['sending'] },
  { label: 'Uncertain', states: ['uncertain'] },
  { label: 'Submitted', states: ['submitted'] },
  { label: 'Conversations', states: ['replied', 'interview'] },
  { label: 'Outcomes', states: ['offer', 'rejected', 'withdrawn'] },
]
const transitions: Record<string, string[]> = {
  draft: ['pending_review', 'submitted', 'withdrawn'],
  pending_review: ['draft', 'submitted', 'withdrawn'],
  approved: ['draft', 'submitted', 'withdrawn'],
  dry_run: ['draft', 'submitted', 'withdrawn'],
  uncertain: ['submitted', 'withdrawn'],
  submitted: ['replied', 'interview', 'offer', 'rejected', 'withdrawn'],
  replied: ['interview', 'offer', 'rejected', 'withdrawn'],
  interview: ['offer', 'rejected', 'withdrawn'],
}
type Event = { status: string; detail: string; actor: string; created_at: string }
type Preview = { mail_to: string; subject: string; body: string; attachment: string; dry_run: boolean }

function ApplicationDetail({ application: item, onChange }: { application: Application; onChange: () => void }) {
  const { data: versions } = useResource<DocumentVersion[]>(item.posting_id ? `/documents?posting_id=${item.posting_id}` : null)
  const events = useResource<Event[]>(`/applications/${item.id}/events`)
  const automation = useResource<{ dry_run: boolean; paused: boolean }>('/applications/automation')
  const [preview, setPreview] = useState<Preview>()
  const action = useMutation()
  const run = (fn: () => Promise<unknown>, message: string) => action.run(async () => {
    await fn()
    events.reload()
    onChange()
  }, message)
  const options = transitions[item.status] ?? []
  return <section className="panel space-y-5">
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div><h2 className="section-title">{item.title}</h2><p className="mt-1 text-sm text-muted-ink">{item.company}</p></div>
      <span className={`pill capitalize ${item.status === 'uncertain' ? 'pill-amber' : ''}`}>{statusName(item.status)}</span>
    </div>
    {item.status === 'uncertain' && item.recipient && <Button variant="outline" disabled={action.busy} onClick={() => run(() => api(`/applications/${item.id}/reconcile`,'POST'), 'Verified the Gmail Sent copy.')}>Check Gmail Sent</Button>}
    {item.gmail_thread_id && <p className="text-sm">Gmail accepted the message. Check Inbox for employer acknowledgment.</p>}
    {item.queue_reason && <p role="status" className="notice-error">{item.queue_reason}</p>}
    {item.destination_quote && <blockquote className="text-sm">{item.destination_quote}</blockquote>}
    <label className="field-label"><input type="checkbox" checked={item.manual_only} disabled={action.busy} onChange={event => {
      const enabled = event.target.checked
      void run(() => api(`/applications/${item.id}/manual-only`, 'PUT', { enabled }), 'Application policy saved.')
    }} /> Manual delivery only</label>
    {item.recipient && <p className="text-sm text-muted-ink">Recruitment address {item.recipient}</p>}
    {item.posting_id && <div className="flex flex-wrap gap-2">
      <Button asChild variant="outline"><Link to={`/studio?posting=${item.posting_id}`}><PencilLine aria-hidden /> Open CV Studio</Link></Button>
      <Button asChild variant="ghost"><Link to={`/discover/${item.posting_id}`}>View internship <ArrowUpRight aria-hidden /></Link></Button>
    </div>}
    {item.posting_id && ['draft', 'pending_review', 'dry_run'].includes(item.status) && <form className="grid gap-3 rounded-lg border border-edge p-4 md:grid-cols-2"
      onSubmit={(event) => {
        event.preventDefault()
        const fields = new FormData(event.currentTarget)
        void run(() => api(`/applications/${item.id}/prepare`, 'PUT', {
          cv_id: Number(fields.get('cv')), email_id: Number(fields.get('email')),
          recipient: fields.get('recipient'), evidence_url: fields.get('evidence'),
          published_recipient_confirmed: fields.has('published'),
        }), 'Application materials saved.')
      }}>
      <label className="field-label">CV version<select name="cv" className="field" defaultValue={item.cv_id ?? ''} required>
        <option value="">Select a CV</option>
        {versions?.filter((document) => document.kind === 'cv').map((document) => <option key={document.id} value={document.id}>#{document.id} · {document.language.toUpperCase()}</option>)}
      </select></label>
      <label className="field-label">Email version<select name="email" className="field" defaultValue={item.email_id ?? ''} required>
        <option value="">Select an email</option>
        {versions?.filter((document) => document.kind === 'email').map((document) => <option key={document.id} value={document.id}>#{document.id} · {document.language.toUpperCase()}</option>)}
      </select></label>
      <label className="field-label">Published recruiting email<input name="recipient" type="email" className="field" defaultValue={item.recipient ?? ''} required /></label>
      <label className="field-label">Address evidence URL<input name="evidence" type="url" className="field" defaultValue={item.recipient_evidence ?? ''} required /></label>
      <label className="flex items-center gap-2 text-sm md:col-span-2"><input type="checkbox" name="published" required /> I verified that this recruiting address is published for the role.</label>
      <Button variant="outline" className="justify-self-start" disabled={action.busy}>Save for review</Button>
    </form>}
    <div className="flex flex-wrap gap-2">
      {item.cv_id && item.email_id && ['pending_review', 'approved', 'dry_run'].includes(item.status) &&
        <Button variant="outline" disabled={action.busy} onClick={() => run(async () => {
          setPreview(await api<Preview>(`/applications/${item.id}/dry-run`, 'POST'))
        }, 'Dry run recorded. No email sent.')}><Mail aria-hidden /> Dry run</Button>}
      {item.cv_id && item.email_id && ['pending_review', 'dry_run'].includes(item.status) &&
        <Button disabled={action.busy} onClick={() => run(() => api(`/applications/${item.id}/approve`, 'POST'), 'Application approved.')}>
          <ClipboardCheck aria-hidden /> Approve</Button>}
      {item.status === 'approved' && automation.data && !automation.data.dry_run && !automation.data.paused &&
        <Button variant="danger" disabled={action.busy} onClick={() => run(() => api(`/applications/${item.id}/send`, 'POST'), 'Delivery attempt recorded. Check the current status.')}>
          <Mail aria-hidden /> Send live email</Button>}
    </div>
    {preview && <article className="rounded-lg bg-muted p-4 text-sm whitespace-pre-wrap">
      <h3 className="mb-2 font-semibold">{preview.subject}</h3><p className="mb-3 text-muted-ink">To {preview.mail_to} · {preview.attachment}</p><p>{preview.body}</p>
    </article>}
    {!!options.length && <form className="flex flex-col gap-3 sm:flex-row sm:items-end" onSubmit={(event) => {
      event.preventDefault()
      const data = new FormData(event.currentTarget)
      void run(() => api(`/applications/${item.id}/status`, 'POST', { status: data.get('status'), evidence: data.get('evidence') }), 'Status updated.')
    }}>
      <label className="field-label">Record status<select name="status" className="field capitalize">{options.map((status) =>
        <option key={status} value={status}>{statusName(status)}</option>)}</select></label>
      <label className="field-label flex-1">Evidence or note<input className="field" name="evidence" minLength={5} required /></label>
      <Button variant="outline" disabled={action.busy}>Update</Button>
    </form>}
    <EmployerForm item={item} versions={versions ?? []} changed={() => { events.reload(); onChange() }} />
    {action.error && <p className="notice-error" role="alert">{action.error}</p>}
    {action.notice && <p className="text-sm text-muted-ink" role="status">{action.notice}</p>}
    <div><h3 className="section-title">Application history</h3>
      {events.error && <p className="notice-error mt-2" role="alert">{events.error}</p>}
      {events.loading && <Loading label="Loading history…" />}
      <ol className="mt-2 space-y-3">{events.data?.map((event, index) => <li className="border-l border-edge pl-3" key={index}>
        <p className="text-sm font-medium">{event.detail}</p><p className="text-xs text-muted-ink">{localDate(event.created_at)} · {event.actor}</p>
      </li>)}</ol>
    </div>
  </section>
}

export function ApplicationsPage() {
  const prepared = useResource<{posting_id:number;application_id:number|null;title:string;status:string;detail:string}[]>('/applications/preparation/results')
  const applications = useResource<Application[]>('/applications?limit=200')
  const [query, setQuery] = useSearchParams()
  const id = Number(query.get('id'))
  const history = useMutation()
  const detail = useResource<Application>(id > 0 ? `/applications/${id}` : null)
  const selected = detail.data
  return <div className="space-y-5">
    {prepared.error && <p className="notice-error" role="alert">{prepared.error}</p>}
    {!!prepared.data?.length && <section className="panel space-y-2"><h2 className="section-title">Background preparation</h2>
      {prepared.data.map(row => <div key={row.posting_id}><Link className="underline" to={row.application_id ? `/applications?id=${row.application_id}` : `/discover/${row.posting_id}`}>{row.title}</Link>
        <p className="text-sm">{statusName(row.status)} · {row.detail}</p></div>)}</section>}
    {applications.error && <p className="notice-error" role="alert">{applications.error}</p>}
    {applications.loading && <Loading label="Loading applications…" />}
    <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
      {lanes.map((lane) => {
        const entries = applications.data?.filter((item) => lane.states.includes(item.status))
        return <section className="rounded-xl border border-edge bg-muted/60 p-3" key={lane.label} aria-label={lane.label}>
          <h2 className="mb-3 text-sm font-semibold">{lane.label} {entries && <span className="ml-1 text-xs font-normal text-muted-ink">{entries.length}</span>}</h2>
          {entries?.length === 0 && <p className="text-xs text-muted-ink">No applications</p>}
          <ul className="space-y-2">{entries?.map((item) => <li key={item.id}>
            <button type="button" aria-pressed={id === item.id} className="w-full rounded-lg border border-edge bg-panel p-3 text-left hover:border-indigo-400"
              onClick={() => setQuery({ id: String(item.id) }, { preventScrollReset: true })}><span className="block text-sm font-semibold">{item.title}</span>
              <span className="mt-1 block text-xs text-muted-ink">{item.company}</span>
              <span className={`pill mt-2 capitalize ${item.status === 'uncertain' ? 'pill-amber' : ''}`}>{statusName(item.status)}</span>
            </button>
          </li>)}</ul>
        </section>
      })}
    </div>
    {detail.error && <p role="alert" className="notice-error">{detail.error}</p>}
    {selected && <ApplicationDetail key={selected.id} application={selected} onChange={() => { applications.reload(); detail.reload() }} />}
    <details className="panel"><summary className="cursor-pointer text-sm font-semibold">Import a previous application</summary>
      <label className="panel field-label">Import historical applications as CSV
      <span className="text-xs">Columns: url, company, title, submitted_at (with timezone), evidence, optional status</span>
      <input type="file" accept=".csv,text/csv" disabled={history.busy} onChange={event => {
        const file=event.target.files?.[0]
        event.target.value=''
        if(file) void history.run(async () => {
          if(file.size>300000) throw new Error('Choose a CSV smaller than 300 KB.')
          await api('/applications/import/csv','POST',{content:await file.text()})
          applications.reload()
        }, 'History imported. Existing applications were retained.')
      }} /></label>
    <form className="mt-4 grid gap-3 sm:grid-cols-2" onSubmit={(event) => {
        event.preventDefault()
        const values = new FormData(event.currentTarget)
        const submitted_at = new Date(String(values.get('submitted_at'))).toISOString()
        void history.run(async () => {
          const result = await api<{ imported: number }>('/applications/import', 'POST', [{
            url: values.get('url'), company: values.get('company'), title: values.get('title'),
            submitted_at, evidence: values.get('evidence'),
          }])
          if (!result.imported) throw new Error('An application already exists for that URL.')
          applications.reload()
        }, 'Previous application recorded.')
      }}>
        <label className="field-label">Internship title<input className="field" name="title" required /></label>
        <label className="field-label">Company<input className="field" name="company" required /></label>
        <label className="field-label">Listing URL<input className="field" name="url" type="url" required /></label>
        <label className="field-label">Submission date<input className="field" name="submitted_at" type="date" required /></label>
        <label className="field-label sm:col-span-2">Submission evidence<input className="field" name="evidence" minLength={5} required /></label>
        {history.error && <p className="notice-error sm:col-span-2" role="alert">{history.error}</p>}
        {history.notice && <p className="text-sm text-muted-ink sm:col-span-2" role="status">{history.notice}</p>}
        <Button className="justify-self-start" disabled={history.busy}>Import application</Button>
      </form>
    </details>
  </div>
}
