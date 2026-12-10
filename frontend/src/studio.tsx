import { Link, useSearchParams } from 'react-router-dom'
import { Loading } from './components/loading'
import { FileDown, FileText, Plus } from 'lucide-react'
import { useState } from 'react'
import { api } from './api'
import { Button } from './components/ui/button'
import { useMutation, useResource } from './resources'
import { localDate, type DocumentVersion, type Language, type Listing } from './types'

type Draft = { subject: string; body: string }
const documentNames = { cv: 'CV', email: 'Application email', cover_letter: 'Cover letter' }

export function StudioPage() {
  const [query] = useSearchParams()
  const posting = query.get('posting')
  const listings = useResource<Listing[]>('/internships?limit=75')
  const documents = useResource<DocumentVersion[]>(posting ? `/documents?posting_id=${posting}` : '/documents')
  const [selected, setSelected] = useState<DocumentVersion>()
  const draft = useResource<Draft>(selected && (selected.kind === 'email' || selected.kind === 'cover_letter') ? `/documents/${selected.id}/content` : null)
  const mutation = useMutation()

  return <div className="space-y-4">
    <form className="panel space-y-4" onSubmit={(event) => {
      event.preventDefault()
      const form = new FormData(event.currentTarget)
      const kind = form.get('kind') as DocumentVersion['kind']
      const posting_id = Number(form.get('posting')) || null
      const language = form.get('language') as Language
      void mutation.run(async () => {
        const document = await api<DocumentVersion>(kind === 'cv' ? '/documents/cv' : '/documents/draft', 'POST',
          kind === 'cv' ? { posting_id, language } : { posting_id, language, kind })
        setSelected(document)
        documents.reload()
      }, 'Document version created.')
    }}>
      <h2 className="section-title">Generate document</h2>
      <div className="grid gap-3 md:grid-cols-[1fr_1.5fr_9rem]">
        <label className="field-label">Document type<select className="field" name="kind">
          {Object.entries(documentNames).map(([key, name]) => <option value={key} key={key}>{name}</option>)}
        </select></label>
        <label className="field-label">Internship<select className="field" name="posting" defaultValue={posting ?? ''} key={listings.data ? 'ready' : 'loading'}>
          <option value="">Choose an internship for tailored documents</option>
          {posting && !listings.data?.some((item) => String(item.id) === posting) && <option value={posting}>Linked internship #{posting}</option>}
          {listings.data?.map((item) => <option value={item.id} key={item.id}>{item.job.title} · {item.job.source.company}</option>)}
        </select></label>
        <label className="field-label">Language<select className="field" name="language"><option value="en">English</option><option value="fr">French</option></select></label>
      </div>
      {mutation.error && <p className="notice-error" role="alert">{mutation.error}</p>}
      {listings.error && <p className="notice-error" role="alert">{listings.error}</p>}
      {mutation.notice && <p className="text-sm text-muted-ink" role="status">{mutation.notice}</p>}
      <Button disabled={mutation.busy}><Plus aria-hidden /> Generate</Button>
      <Button asChild variant="ghost" className="ml-2"><Link to="/profile">Edit verified facts</Link></Button>
    </form>
    <div className="grid gap-4 xl:grid-cols-[minmax(17rem,.7fr)_1.3fr]">
      <section className="panel">
        <h2 className="section-title">Saved versions</h2>
        {documents.error && <p role="alert" className="notice-error mt-3">{documents.error}</p>}
        {documents.loading && <Loading label="Loading documents…" />}
        {documents.data?.length === 0 && <p className="empty">No documents have been generated.</p>}
        <ul className="mt-3 divide-y divide-edge">{documents.data?.map((item) => <li key={item.id}>
          <button type="button" className="flex w-full items-start gap-3 rounded-lg p-3 text-left hover:bg-muted"
            aria-pressed={selected?.id === item.id} onClick={() => setSelected(item)}>
            <FileText className="mt-0.5 size-4 shrink-0 text-muted-ink" aria-hidden />
            <span><span className="block text-sm font-medium">{item.kind === 'original_cv' ? 'Original CV' : documentNames[item.kind]} · {item.language.toUpperCase()}</span>
              <span className="block text-xs text-muted-ink">{localDate(item.created_at)} · Version #{item.id}{item.stale ? ' · Stale' : ''}</span></span>
          </button>
        </li>)}</ul>
      </section>
      <section className="panel">
        <div className="flex items-center justify-between gap-2"><h2 className="section-title">Preview</h2>
          {selected && <Button asChild variant="outline"><a href={`/api/documents/${selected.id}/content`} download>
            <FileDown aria-hidden /> Download</a></Button>}
        </div>
        {!selected && <p className="empty">Choose a saved document.</p>}
        {selected?.kind === 'cv' && <iframe title="Generated CV preview" className="mt-4 h-[65vh] w-full rounded-lg border border-edge"
          src={`/api/documents/${selected.id}/content`} />}
        {draft.loading && <Loading label="Loading draft…" />}
        {draft.error && <p className="notice-error mt-3" role="alert">{draft.error}</p>}
        {draft.data && selected && !selected.stale && <details key={selected.id} className="mt-3"><summary>Edit draft</summary>
          <form className="space-y-2" onSubmit={e => {
            e.preventDefault()
            const fields = new FormData(e.currentTarget)
            void mutation.run(async () => {
              setSelected(await api<DocumentVersion>(`/documents/${selected.id}/edit`,'POST',{subject:fields.get('subject'),body:fields.get('body')}))
              documents.reload()
            }, 'Saved a new version. Select it when preparing the application.')
          }}><label className="field-label">Subject<input className="field" required maxLength={200} name="subject" defaultValue={draft.data.subject}/></label>
            <label className="field-label">Body<textarea className="field" required rows={8} maxLength={10000} name="body" defaultValue={draft.data.body}/></label><Button disabled={mutation.busy}>Save version</Button></form></details>}
        {draft.data && <article className="mt-4 align-top text-sm whitespace-pre-wrap">
          <h3 className="mb-3 font-semibold">{draft.data.subject}</h3><div>{draft.data.body}</div></article>}
      </section>
    </div>
  </div>
}
