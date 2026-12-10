import { useState } from 'react'
import { api } from './api'
import { Button } from './components/ui/button'
import { useMutation, useResource } from './resources'
import type { Application, DocumentVersion, Listing } from './types'

type Preview = {
  ready: boolean; blockers: string[]; fields: string[]; source_url: string; fingerprint: string | null; live_available: boolean
}

export function EmployerForm({ item, versions, changed }: {
  item: Application; versions: DocumentVersion[]; changed: () => void
}) {
  const job = useResource<Listing>(item.posting_id ? `/internships/${item.posting_id}` : null)
  const [cv, setCv] = useState('')
  const [preview, setPreview] = useState<Preview>()
  const action = useMutation()
  if (job.data?.job.source.kind !== 'greenhouse' || !['draft', 'pending_review', 'approved', 'dry_run'].includes(item.status)) return null
  const documents = versions.filter((document) => document.kind === 'cv')
  return <details className="rounded-lg border border-edge p-4">
    <summary className="cursor-pointer text-sm font-semibold">Employer form</summary>
    <form className="mt-4 flex flex-wrap items-end gap-3" onSubmit={(event) => {
      event.preventDefault()
      void action.run(async () => setPreview(await api<Preview>(`/applications/${item.id}/greenhouse/preview`, 'POST', { cv_id: Number(cv) })))
    }}>
      <label className="field-label flex-1">CV for employer form<select className="field" required value={cv}
        onChange={(event) => { setCv(event.target.value); setPreview(undefined) }}>
        <option value="">Select CV</option>
        {documents.map((document) => <option key={document.id} value={document.id}>#{document.id} · {document.language.toUpperCase()}</option>)}
      </select></label>
      <Button variant="outline" disabled={action.busy}>Inspect employer form</Button>
    </form>
    {preview && <div className="mt-4 space-y-3">
      <p className="text-sm">{preview.ready ? 'The form can be prepared with verified details.' : 'This form needs manual review.'}</p>
      {!!preview.fields.length && <p className="text-sm text-muted-ink">{preview.fields.join(', ').replaceAll('_', ' ')}</p>}
      {!!preview.blockers.length && <ul className="list-disc pl-4 text-sm text-muted-ink">{preview.blockers.map((blocker, index) => <li key={index}>{blocker}</li>)}</ul>}
      <Button asChild variant="outline"><a href={preview.source_url} target="_blank" rel="noreferrer">Open original listing</a></Button>
      {preview.ready && preview.live_available && <form className="flex flex-wrap items-end gap-3" onSubmit={(event) => {
        event.preventDefault()
        const confirmation = new FormData(event.currentTarget).get('confirmation')
        void action.run(async () => {
          await api(`/applications/${item.id}/greenhouse/send`, 'POST',
            { cv_id: Number(cv), fingerprint: preview.fingerprint, confirmation })
          changed()
        })
      }}>
        <label className="field-label flex-1">Type SEND AUTHORIZED FORM<input className="field" name="confirmation" required /></label>
        <Button variant="danger" disabled={action.busy}>Submit to employer</Button>
      </form>}
    </div>}
    {action.error && <p className="notice-error mt-3" role="alert">{action.error}</p>}
  </details>
}
