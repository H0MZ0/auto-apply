import { Link } from 'react-router-dom'
import { Loading } from './components/loading'
import { api } from './api'
import { Button } from './components/ui/button'
import { useMutation, useResource } from './resources'
import { localDate } from './types'

type FollowUp = { application_id: number; due_at: string; subject: string; body: string }

export function FollowUps() {
  const drafts = useResource<FollowUp[]>('/followups')
  const action = useMutation()
  return <section className="panel">
    <h2 className="section-title">Follow-up drafts</h2>
    {drafts.loading && <Loading label="Loading follow-ups…" />}
    {(drafts.error || action.error) && <p className="notice-error mt-3" role="alert">{drafts.error ?? action.error}</p>}
    {action.notice && <p className="mt-3 text-sm text-muted-ink" role="status">{action.notice}</p>}
    {drafts.data?.length === 0 && <p className="empty">No confirmed applications need a follow-up yet.</p>}
    <div className="mt-3 divide-y divide-edge">{drafts.data?.map((draft) => <details key={draft.application_id} className="py-3">
      <summary className="cursor-pointer text-sm font-medium">{draft.subject}</summary>
      <p className="mt-2 text-xs text-muted-ink">Due {localDate(draft.due_at)}</p>
      <p className="mt-3 text-sm whitespace-pre-wrap">{draft.body}</p>
      <div className="mt-4 flex flex-wrap gap-2">
        <Button variant="outline" onClick={() => action.run(async () => {
          await navigator.clipboard.writeText(draft.body)
        }, 'Follow-up text copied.')}>Copy draft</Button>
        <Button asChild variant="ghost"><Link to={`/applications?id=${draft.application_id}`}>View application</Link></Button>
        {(['handled', 'dismissed'] as const).map((state) =>
          <Button variant="ghost" key={state} disabled={action.busy} onClick={() => action.run(async () => {
            await api(`/followups/${draft.application_id}/status`, 'POST', { state })
            drafts.reload()
          }, 'Follow-up closed.')}>{state === 'handled' ? 'Mark handled' : 'Dismiss'}</Button>)}
      </div>
    </details>)}</div>
  </section>
}
