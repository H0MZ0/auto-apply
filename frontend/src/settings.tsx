import { useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { Loading } from './components/loading'
import { Bot, Database, Mail, PauseCircle, Play, Plus, RefreshCw } from 'lucide-react'
import { ChatGPTSettings } from './chatgpt'
import { api } from './api'
import { Button } from './components/ui/button'
import { useMutation, useResource } from './resources'
import { localDate } from './types'

type Source = { kind: 'greenhouse' | 'lever' | 'lever_eu' | 'smartrecruiters' | 'smartrecruiters_ma' | 'ashby'; key: string; company: string; enabled: boolean; official_domain: string | null; observed_count: number; intern_count: number; qualified_count: number; last_attempt_at: string | null; last_success_at: string | null; last_error: string | null; failure_streak: number }
export const sourceName: Record<Source['kind'], string> = {
  greenhouse: 'Greenhouse', lever: 'Lever', lever_eu: 'Lever EU',
  smartrecruiters: 'SmartRecruiters', smartrecruiters_ma: 'SmartRecruiters Morocco', ashby: 'Ashby',
}

type Automation = {
  dry_run: boolean
  preparation_enabled: boolean
  automatic_enabled: boolean
  owner_authorized: boolean
  paused: boolean
  company_limit:number
  mode:string
  minimum_score: number
  daily_limit: number
}
type AI = {
  requests: number
  daily_limit: number
  input_limit: number
  output_limit: number
  providers: { name: string; model: string | null; status: string; requests: number; checked_at: string | null }[]
}
const providerNames: Record<string, string> = { chatgpt: 'ChatGPT plan', openrouter: 'OpenRouter Free', gemini: 'Gemini free tier', local: 'Local model' }

function JobAlertSources({ onSync }: { onSync: () => void }) {
  const gmail = useResource<{ connected: boolean }>('/integrations/gmail')
  const labels = useResource<{ selected: string; labels: { id: string; name: string }[] }>(
    gmail.data?.connected ? '/inbox/alert-labels' : null,
  )
  const action = useMutation()
  return <section className="panel space-y-3">
    <h2 className="section-title">Job alerts</h2>
    <div className="flex flex-wrap gap-4 text-sm">
      <a className="underline" href="https://www.linkedin.com/jobs/search/?keywords=stage%20informatique&location=Morocco" target="_blank" rel="noreferrer">Search LinkedIn</a>
      <a className="underline" href="https://ma.indeed.com/jobs?q=stage+informatique" target="_blank" rel="noreferrer">Search Indeed</a>
      <a className="underline" href="https://www.stagiaires.ma/stage-emploi-maroc" target="_blank" rel="noreferrer">Search Stagiaires.ma</a>
    </div>
    <p className="text-sm text-muted-ink">Enable email alerts on LinkedIn and Indeed. In Gmail, apply a dedicated label to those messages and choose it here. Recognized vacancies, including Stagiaires.ma links received in labeled messages, appear under Discovery suggestions.</p>
    {gmail.loading || labels.loading ? <Loading label="Checking Gmail alert settings…" /> : null}
    {gmail.data && !gmail.data.connected && <p className="text-sm">Connect Gmail in Settings to import alerts.</p>}
    {labels.data && <form key={labels.data.selected} className="flex flex-wrap items-end gap-3" onSubmit={event => {
      event.preventDefault()
      const label = new FormData(event.currentTarget).get('label')
      void action.run(async () => {
        await api('/inbox/alert-labels', 'PUT', { label_id: label })
        labels.reload()
      }, 'Gmail alert label saved.')
    }}>
      <label className="field-label">Gmail alert label
        <select className="field" name="label" defaultValue={labels.data.labels.some(label => label.id === labels.data?.selected) ? labels.data.selected : ''}>
          <option value="">Disabled</option>
          {labels.data.labels.map(label => <option key={label.id} value={label.id}>{label.name}</option>)}
        </select>
      </label>
      <Button disabled={action.busy}>Save label</Button>
      <Button type="button" variant="outline" onClick={labels.reload}>Refresh labels</Button>
      {labels.data.selected && <Button type="button" variant="outline" disabled={action.busy} onClick={() => action.run(async () => {
        await api('/inbox/sync', 'POST')
        onSync()
      }, 'Gmail synced. Check Discovery suggestions.')}>Sync Gmail now</Button>}
    </form>}
    {(gmail.error || labels.error || action.error) && <p className="notice-error" role="alert">{gmail.error || labels.error || action.error}</p>}
    {action.notice && <p role="status">{action.notice}</p>}
  </section>
}

export function SourcesPage() {
  const [preview, setPreview] = useState<{found:number;skipped:number;items:{title:string;url:string}[];company:string} | null>(null)
  const formRef = useRef<HTMLFormElement>(null)
  const leads = useResource<{key:string;origin:string;title:string;url:string;detail:string;board:string|null}[]>('/leads')
  const sources = useResource<Source[]>('/sources')
  const change = useMutation()
  return <div className="space-y-4">
    <JobAlertSources onSync={leads.reload} />
    {sources.data && !sources.data.some(source => source.enabled) && <p className="notice-error" role="status">Discovery has no enabled company boards. Review a source below and add it to start scheduled scans.</p>}
    <section className="panel space-y-3"><h2 className="section-title">Suggested boards</h2>
      {[{company: 'Forvis Mazars Collaborative Team', kind:'smartrecruiters_ma', key:'MAZARS', url:'https://jobs.smartrecruiters.com/MAZARS/744000156270410', domain:'forvismazars.com'},
        {company:'Linear', kind:'ashby', key:'linear', url:'https://linear.app/careers', domain:'linear.app'}].map(board =>
        <div key={board.key} className="flex items-center justify-between gap-2"><a href={board.url} target="_blank" rel="noreferrer" className="underline">{board.company}</a>
          <Button variant="outline" onClick={() => {
            for (const field of ['kind', 'company', 'key', 'domain'] as const) {
              const input = formRef.current?.elements.namedItem(field) as HTMLInputElement | null
              if (input) input.value = board[field]
            }
            formRef.current?.scrollIntoView({block:'center'})
          }}>Review board</Button></div>)}
    </section>
    {leads.error && <p role="alert" className="notice-error">{leads.error}</p>}
    {!!leads.data?.length && <section className="panel space-y-3"><h2 className="section-title">Discovery suggestions</h2>
      {leads.data.map(lead => <article key={lead.key}><a className="underline" href={lead.url} rel="noreferrer" target="_blank">{lead.title} · {lead.origin}</a>
        <p className="text-sm">{lead.detail}</p>{lead.board && <p className="text-xs">Board reference: {lead.board} <Button variant="ghost" onClick={()=>{
          const [kind,key]=lead.board!.split(':')
          const form=formRef.current
          if(!form) return
          form.reset()
          ;(form.elements.namedItem('kind') as HTMLSelectElement).value=kind
          ;(form.elements.namedItem('key') as HTMLInputElement).value=key
          ;(form.elements.namedItem('company') as HTMLInputElement).focus()
        }}>Review employer and board</Button></p>}
        <Button variant="ghost" disabled={change.busy} onClick={() => change.run(async () => { await api(`/leads/${lead.key}/dismiss`, 'POST'); leads.reload() }, 'Suggestion dismissed.')}>Dismiss</Button></article>)}
    </section>}
    <form ref={formRef} className="panel space-y-4" onSubmit={(event) => {
      event.preventDefault()
      const form = event.currentTarget
      const values = new FormData(form)
      void change.run(async () => {
        await api('/sources', 'PUT', { kind: values.get('kind'), key: values.get('key'), company: values.get('company'), official_domain: values.get('domain') || null, enabled: values.get('enable') === 'on' })
        form.reset()
        sources.reload()
      }, 'Source saved.')
    }}>
      <h2 className="section-title">Add company board</h2>
      <div className="grid gap-3 sm:grid-cols-3">
        <label className="field-label">Provider<select className="field" name="kind">
          {Object.entries(sourceName).map(([kind, name]) => <option value={kind} key={kind}>{name}</option>)}
        </select></label>
        <label className="field-label">Board identifier<input className="field" name="key" pattern="[a-zA-Z0-9][a-zA-Z0-9_.-]{0,99}" required /></label>
        <label className="field-label">Company name<input className="field" name="company" maxLength={300} required /></label>
      </div>
      <label className="field-label">Verified employer email domain (optional)<input name="domain" className="field" placeholder="employer.example" /></label>
      <label className="field-label"><input name="enable" type="checkbox" /> Enable scheduled scans now</label>
      <Button disabled={change.busy}><Plus aria-hidden /> Add board</Button>
    </form>
    <section className="panel space-y-3"><h2 className="section-title">Source registry</h2>
      <Button variant="outline" disabled={!sources.data?.length} onClick={() => {
        const registry = sources.data?.map(({kind,key,company,enabled,official_domain}) => ({kind,key,company,enabled,official_domain}))
        const url = URL.createObjectURL(new Blob([JSON.stringify(registry,null,2)], {type:'application/json'}))
        const download = document.createElement('a')
        download.href=url
        download.download='internship-sources.json'
        download.click()
        setTimeout(() => URL.revokeObjectURL(url), 1000)
      }}>Export registry</Button>
      <label className="field-label">Import boards for review (JSON)<input type="file" accept="application/json,.json" disabled={change.busy} onChange={event => {
        const file=event.target.files?.[0]
        event.target.value=''
        if(file) void change.run(async () => {
          if(file.size > 200000) throw new Error('Choose a registry smaller than 200 KB.')
          await api('/sources/import','POST',JSON.parse(await file.text()))
          sources.reload()
        }, 'New boards imported disabled. Verify their employer domains before enabling them.')
      }} /></label>
    </section>
    {preview && <section className="panel" aria-live="polite"><h2 className="section-title">{preview.company} preview</h2><p>{preview.found} listings · {preview.skipped} malformed rows</p>
      <ul>{preview.items.map(item => <li key={item.url}><a className="underline" href={item.url} target="_blank" rel="noreferrer">{item.title}</a></li>)}</ul></section>}
    {change.error && <p className="notice-error" role="alert">{change.error}</p>}
    {change.notice && <p className="text-sm text-muted-ink" role="status">{change.notice}</p>}
    <section className="panel">
      <h2 className="section-title">Company boards</h2>
      {sources.error && <p className="notice-error mt-3" role="alert">{sources.error}</p>}
      {sources.loading && <Loading label="Loading sources…" />}
      {sources.data?.length === 0 && <p className="empty">No company boards configured.</p>}
      <ul className="mt-2 divide-y divide-edge">{sources.data?.map((source) => <li className="flex flex-wrap items-center justify-between gap-3 py-3"
        key={`${source.kind}-${source.key}`}>
        <div><p className="text-sm font-medium">{source.company}</p>
          <p className="text-xs text-muted-ink">{sourceName[source.kind]} · {source.key} · {source.enabled ? 'Enabled' : 'Disabled'}</p>
          <p className="text-xs text-muted-ink">{source.last_success_at ? `Last complete scan ${localDate(source.last_success_at)} · ${source.observed_count} postings · ${source.intern_count} internships · ${source.qualified_count} eligible before owner reviews` : 'No successful scan yet'}</p>
          {source.last_error && <p className="text-sm" role="alert">{source.last_error} ({source.failure_streak} consecutive failures)</p>}</div>
        <div className="flex gap-2">
          {!source.enabled && !source.last_attempt_at && <Button variant="ghost" disabled={change.busy} onClick={()=>change.run(async()=>{
            await api(`/sources/${source.kind}/${source.key}`,'DELETE')
            sources.reload()
          },'Unused board removed.')}>Remove unused board</Button>}
          {!source.enabled && <Button variant="outline" disabled={change.busy} onClick={() => change.run(async () => {
            const result=await api<{found:number;skipped:number;items:{title:string;url:string}[]}>(`/sources/${source.kind}/${source.key}/preview`, 'POST')
            setPreview({...result, company: source.company})
          }, 'Preview completed.')}>Preview board</Button>}
          <Button variant="outline" disabled={change.busy || !source.enabled} onClick={() => change.run(async () => {
            await api(`/sources/${source.kind}/${source.key}/scan`, 'POST')
            sources.reload()
          }, 'Source scan completed.')}><RefreshCw aria-hidden /> Scan</Button>
          <Button variant="ghost" disabled={change.busy} onClick={() => change.run(async () => {
            await api('/sources', 'PUT', { kind: source.kind, key: source.key, company: source.company, enabled: !source.enabled })
            sources.reload()
          }, source.enabled ? 'Source disabled.' : 'Source enabled.')}>{source.enabled ? 'Disable' : 'Enable'}</Button>
        </div>
      </li>)}</ul>
    </section>
  </div>
}

export function AutomationPage() {
  const automation = useResource<Automation>('/applications/automation')
  const ai = useResource<AI>('/system/ai')
  const action = useMutation()
  const controls = automation.data
  return <div className="space-y-4">
    <section className="panel space-y-4">
      <h2 className="section-title">Application delivery</h2>
      {automation.error && <p className="notice-error" role="alert">{automation.error}</p>}
      {automation.loading && <Loading label="Loading controls…" />}
      {controls && <>
        <div className="flex flex-wrap gap-2">
          <span className={`pill ${controls.dry_run ? 'pill-amber' : 'pill-green'}`}>{controls.dry_run ? 'Dry run' : 'Live delivery enabled'}</span>
          <span className="pill">{controls.paused ? 'Paused' : 'Available'}</span>
          <span className="pill">{controls.owner_authorized ? 'Autonomous authorized' : 'Autonomous off'}</span>
        </div>
        <Button variant="outline" disabled={action.busy} onClick={() => action.run(async () => {
          await api('/applications/automation/preparation', 'PUT', { enabled: !controls.preparation_enabled })
          automation.reload()
        }, 'Preparation setting saved.')}>{controls.preparation_enabled ? 'Disable' : 'Enable'} background preparation</Button>
        <p className="text-sm text-muted-ink">{controls.mode} · Minimum autonomous score {controls.minimum_score}/100 · {controls.daily_limit} attempts per day · {controls.company_limit} per company. Edit limits in the server configuration.</p>
        <div className="flex flex-wrap gap-2">
          <Button variant={controls.paused ? 'outline' : 'danger'} disabled={action.busy} onClick={() => action.run(async () => {
            await api('/applications/automation/pause', 'PUT', {
              paused: !controls.paused, confirmation: controls.paused ? 'RESUME APPLICATIONS' : '',
            })
            automation.reload()
          }, controls.paused ? 'Delivery resumed.' : 'Application delivery paused.')}>
            {controls.paused ? <Play aria-hidden /> : <PauseCircle aria-hidden />}{controls.paused ? 'Resume delivery' : 'Emergency pause'}
          </Button>
          {controls.owner_authorized && <Button variant="outline" disabled={action.busy} onClick={() => action.run(async () => {
            await api('/applications/automation', 'PUT', { enabled: false })
            automation.reload()
          }, 'Autonomous delivery disabled.')}>Disable autonomous delivery</Button>}
        </div>
        {!controls.owner_authorized && !controls.dry_run && controls.automatic_enabled && <form className="flex flex-wrap items-end gap-3"
          onSubmit={(event) => {
            event.preventDefault()
            const confirmation = new FormData(event.currentTarget).get('confirmation')
            void action.run(async () => {
              await api('/applications/automation', 'PUT', { enabled: true, confirmation })
              automation.reload()
            }, 'Autonomous delivery authorized.')
          }}>
          <label className="field-label flex-1">Type ENABLE AUTONOMOUS APPLICATIONS<input className="field" name="confirmation" required /></label>
          <Button variant="danger" disabled={action.busy}>Authorize autonomous delivery</Button>
        </form>}
      </>}
      {action.error && <p className="notice-error" role="alert">{action.error}</p>}
      {action.notice && <p className="text-sm text-muted-ink" role="status">{action.notice}</p>}
    </section>
    <section className="panel">
      <div className="flex justify-between gap-2"><h2 className="section-title">Free inference providers</h2><Bot className="size-4 text-muted-ink" aria-hidden /></div>
      {ai.error && <p className="notice-error mt-3" role="alert">{ai.error}</p>}
      {ai.loading && <Loading label="Loading AI usage…" />}
      {ai.data && <>
        <p className="mt-3 text-sm text-muted-ink">{ai.data.requests}/{ai.data.daily_limit} requests today · {ai.data.input_limit} input and {ai.data.output_limit} output token limits</p>
        <ul className="mt-2 divide-y divide-edge">{ai.data.providers.map((provider) => <li className="flex justify-between gap-2 py-3 text-sm" key={provider.name}>
          <div><strong className="font-medium">{providerNames[provider.name]}</strong>
            {provider.model && <p className="text-xs text-muted-ink">{provider.model} · {provider.requests} requests</p>}</div>
          <span className="pill capitalize">{provider.status}</span>
        </li>)}</ul>
      </>}
      <p className="mt-4 text-sm text-muted-ink">Deterministic matching continues when providers are disabled or out of quota.</p>
    </section>
  </div>
}

export function SettingsPage() {
  const gmail = useResource<{ configured: boolean; connected: boolean; self_test_enabled?:boolean }>('/integrations/gmail')
  const telegram = useResource<{ configured: boolean; last_sent_at: string | null }>('/system/telegram')
  const system = useResource<{ worker_healthy: boolean; last_backup_at: string | null; backup_overdue:boolean; offhost_copy_at:string|null; jobs:{name:string;status:string;finished_at:string|null;next_at:string|null;duration_seconds:number|null;metrics:Record<string,string|number>|null}[] }>('/system/status')
  const action = useMutation()
  const [query] = useSearchParams()
  const callback = query.get('gmail')
  return <div className="grid gap-4 xl:grid-cols-2">
    <ChatGPTSettings />
    <section className="panel space-y-4">
      <div className="flex justify-between"><h2 className="section-title">Gmail</h2><Mail className="size-4 text-muted-ink" aria-hidden /></div>
      {callback === 'connected' && <p className="text-sm" role="status">Google authorization completed.</p>}
      {callback === 'error' && <p className="notice-error" role="alert">Authorization did not complete. Check the configured account and permissions.</p>}
      {gmail.error && <p className="notice-error" role="alert">{gmail.error}</p>}
      {gmail.data?.connected && gmail.data.self_test_enabled && <Button variant="outline" disabled={action.busy} onClick={() => action.run(async () => {
        await api('/integrations/gmail/self-test','POST')
      }, 'Test message verified in the owner mailbox Sent folder.')}>Send a test to my own mailbox</Button>}
      {gmail.loading && <Loading label="Checking Gmail connection…" />}
      {gmail.data && <p className="text-sm text-muted-ink">{gmail.data.connected ? 'Owner mailbox connected.' : gmail.data.configured ? 'Ready for Google authorization.' : 'Set Gmail OAuth configuration on the server to connect.'}</p>}
      {gmail.data?.configured && <Button variant="outline" disabled={action.busy} onClick={() => action.run(async () => {
        const { url } = await api<{ url: string }>('/integrations/gmail/authorize', 'POST')
        if (new URL(url).origin !== 'https://accounts.google.com') throw new Error('Unexpected Google authorization URL')
        window.location.assign(url)
      })}>{gmail.data.connected ? 'Reconnect Gmail' : 'Connect Gmail'}</Button>}
      {gmail.data?.connected && <Button variant="outline" disabled={action.busy} onClick={() => action.run(async () => {
        await api('/integrations/gmail/check','POST')
      }, 'Google confirmed access to the configured owner mailbox.')}>Verify mailbox access</Button>}
      {gmail.data?.connected && <Button variant="ghost" disabled={action.busy} onClick={() => action.run(async () => {
        await api('/integrations/gmail/disconnect', 'POST')
        gmail.reload()
      }, 'Gmail disconnected.')}>Disconnect</Button>}
      {action.error && <p className="notice-error" role="alert">{action.error}</p>}
      {action.notice && <p className="text-sm text-muted-ink" role="status">{action.notice}</p>}
    </section>
    <section className="panel space-y-4">
      <div className="flex justify-between"><h2 className="section-title">System integrations</h2><Database className="size-4 text-muted-ink" aria-hidden /></div>
      {(telegram.error || system.error) && <p role="alert" className="notice-error">{telegram.error ?? system.error}</p>}
      {(telegram.loading || system.loading) && <Loading label="Checking services…" />}
      {telegram.data && <p className="text-sm">Telegram <span className="pill ml-1">{telegram.data.configured ? 'Configured' : 'Disabled'}</span>
        {telegram.data.last_sent_at && <span className="mt-1 block text-xs text-muted-ink">Last notification {localDate(telegram.data.last_sent_at)}</span>}</p>}
      {system.data && <div className="space-y-3 text-sm">
        <p>Worker <span className={`pill ml-1 ${system.data.worker_healthy ? 'pill-green' : 'pill-amber'}`}>{system.data.worker_healthy ? 'Online' : 'Heartbeat unavailable'}</span></p>
        <p>{system.data.last_backup_at ? `Last encrypted backup ${localDate(system.data.last_backup_at)}` : 'No successful backup recorded.'}</p>
        {system.data.backup_overdue && <p className="notice-error">Encrypted backup overdue or missing.</p>}
        <p>{system.data.offhost_copy_at ? `Backup copy verified on configured mount · ${localDate(system.data.offhost_copy_at)}` : 'No verified off-host backup copy recorded.'}</p>
        <ul>{system.data.jobs.map(j => <li key={j.name}>{j.name} · {j.status} · {j.finished_at ? localDate(j.finished_at) : 'In progress'}{j.duration_seconds != null && ` · ${Math.round(j.duration_seconds)}s`}
          {j.next_at && ` · Next ${localDate(j.next_at)}`}{j.metrics && <small className="block">{Object.entries(j.metrics).filter(([,v]) => v!=='').map(([k,v]) => `${k}: ${v}`).join(' · ')}</small>}</li>)}</ul>
      </div>}
    </section>
  </div>
}

export function LogsPage() {
  const logs = useResource<{ id: number; category: string; level: string; detail: string; created_at: string }[]>('/system/logs')
  return <section className="panel">
    <div className="flex items-center justify-between gap-2"><h2 className="section-title">Operational events</h2>
      <Button variant="outline" disabled={logs.loading} onClick={logs.reload}><RefreshCw aria-hidden /> Refresh</Button></div>
    {logs.error && <p className="notice-error mt-3" role="alert">{logs.error}</p>}
    {logs.loading && <Loading label="Loading events…" />}
    {logs.data?.length === 0 && <p className="empty">No operational events recorded.</p>}
    <ul className="mt-3 divide-y divide-edge">{logs.data?.map((event) => <li key={event.id} className="flex flex-wrap justify-between gap-2 py-3">
      <div><p className="text-sm font-medium">{event.detail}</p><p className="text-xs text-muted-ink">{event.category} · {localDate(event.created_at)}</p></div>
      <span className={`pill self-start capitalize ${event.level === 'error' ? 'pill-amber' : ''}`}>{event.level}</span>
    </li>)}</ul>
  </section>
}
