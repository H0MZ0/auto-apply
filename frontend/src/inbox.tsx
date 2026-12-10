import { Link } from 'react-router-dom'
import { Loading } from './components/loading'
import { RefreshCw, Upload } from 'lucide-react'
import { api } from './api'
import { Button } from './components/ui/button'
import { FollowUps } from './followups'
import { useMutation, useResource } from './resources'
import { localDate } from './types'

type InboxEntry = { gmail_id: string; application_id: number; sender: string; subject: string; snippet: string; kind: string; received_at: string }

export function InboxPage() {
  const inbox = useResource<InboxEntry[]>('/inbox')
  const sync = useMutation()
  const imported = useMutation()
  return <div className="space-y-4">
    <section className="panel">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="section-title">Employer replies</h2>
        <Button variant="outline" disabled={sync.busy} onClick={() => sync.run(async () => {
          await api('/inbox/sync', 'POST')
          inbox.reload()
        }, 'Mailbox sync complete.')}><RefreshCw aria-hidden /> Sync Gmail</Button>
      </div>
      {(inbox.error || sync.error) && <p className="notice-error mt-3" role="alert">{inbox.error ?? sync.error}</p>}
      {sync.notice && <p className="mt-3 text-sm text-muted-ink" role="status">{sync.notice}</p>}
      {inbox.loading && <Loading label="Loading replies…" />}
      {inbox.data?.length === 0 && <p className="empty">No employer replies found in tracked Gmail threads.</p>}
      <ul className="mt-3 divide-y divide-edge">{inbox.data?.map((item) => <li key={item.gmail_id} className="space-y-2 py-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <Link className="font-medium hover:text-indigo-600" to={`/applications?id=${item.application_id}`}>{item.subject || 'Employer reply'}</Link>
          <span className="pill capitalize">{item.kind}</span>
        </div>
        <p className="text-xs text-muted-ink">{item.sender} · {localDate(item.received_at)}</p>
        <p className="text-sm">{item.snippet}</p>
      </li>)}</ul>
    </section>
    <FollowUps />
    <form className="panel space-y-4" onSubmit={(event) => {
      event.preventDefault()
      const fields = new FormData(event.currentTarget)
      const file = fields.get('email')
      void imported.run(async () => {
        if (!(file instanceof File) || file.size > 400_000) throw new Error('Choose an email file under 400 KB.')
        await api('/recruitment-import', 'POST', {
          original: await file.text(), company: fields.get('company'), url: fields.get('url'),
        })
      }, 'Recruitment alert imported. Check the review queue.')
    }}>
      <h2 className="section-title">Import recruitment email</h2>
      <label className="field-label">Email file<input className="field" type="file" name="email" accept=".eml,message/rfc822" required /></label>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="field-label">Company<input className="field" name="company" required /></label>
        <label className="field-label">Original listing URL<input className="field" type="url" name="url" required /></label>
      </div>
      {imported.error && <p className="notice-error" role="alert">{imported.error}</p>}
      {imported.notice && <p className="text-sm text-muted-ink" role="status">{imported.notice}</p>}
      <Button disabled={imported.busy}><Upload aria-hidden /> Import email</Button>
    </form>
  </div>
}
