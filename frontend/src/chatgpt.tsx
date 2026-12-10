import { useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api } from './api'
import { Button } from './components/ui/button'
import { Loading } from './components/loading'
import { useMutation, useResource } from './resources'

const path = '/integrations/chatgpt'
type Connection = {
  origin: string | null; configured: boolean; connected: boolean; enabled: boolean
  scheduled: boolean; worker_enabled: boolean; active: string | null
  accounts: { id: string; label: string }[]; models: Record<string, string>; model: string
}
const outcomes: Record<string, string> = {
  connected: 'Account connected. Review your usage permissions below.',
  declined: 'ChatGPT authorization was declined.',
  expired: 'This sign-in attempt expired or belongs to another owner session. Start again.',
  permission_missing: 'Account verified. To enable plan usage, continue with the saved account and grant permission.',
  invalid: 'ChatGPT returned a different or incomplete registration. Start again.',
  failed: 'Could not verify the account, plan permission or available models. Check ChatGPT access and reconnect.',
}

export function ChatGPTSettings() {
  const connection = useResource<Connection>(path)
  const action = useMutation()
  const [query] = useSearchParams()
  const [selected, select] = useState('')
  const data = connection.data
  const usage = <a className="underline" href="https://chatgpt.com/settings/usage" target="_blank" rel="noreferrer">ChatGPT usage settings</a>
  return <section className="panel space-y-4">
    <h2 className="section-title">ChatGPT</h2>
    <p className="text-sm text-muted-ink">Use your plan to analyze internships and select verified experience for CVs and application emails.</p>
    {connection.loading && <Loading label="Checking ChatGPT connection…" />}
    {query.get('chatgpt') && <p role="status">{outcomes[query.get('chatgpt')!]}</p>}
    {data && (!data.origin
      ? <p>This hosted installation needs separate approval for ChatGPT plan usage. <a className="underline" href="https://developers.openai.com/siwc/request-client-id">OpenAI registration</a></p>
      : !data.configured ? <p>Set CREDENTIAL_ENCRYPTION_KEY on the server and recreate the containers to enable sign-in.</p>
      : location.origin !== data.origin ? <a className="underline" href={data.origin + '/settings'}>Open local Settings on 127.0.0.1 to connect ChatGPT</a>
      : <>
        {data.active && !data.connected && <p role="status">Reconnect your saved account to grant plan access.</p>}
        {data.connected && <p role="status">Connected as {data.accounts.find(a => a.id === data.active)?.label}. Analysis is {data.enabled ? 'enabled' : 'off'}.</p>}
        {!data.active && data.accounts.length > 0 && <label className="block">ChatGPT registration
          <select value={selected} onChange={e => select(e.target.value)}><option value="">New account or workspace</option>
            {data.accounts.map(a => <option key={a.id} value={a.id}>{a.label} · {a.id.slice(-8)}</option>)}</select></label>}
        <Button data-oai-siwc-button="" disabled={action.busy} onClick={() => action.run(async () => {
          const { url } = await api<{url:string}>(path + '/authorize', 'POST', { account: data.active || selected || null })
          const target = new URL(url)
          if (target.origin !== 'https://auth.openai.com' || target.pathname !== '/api/accounts/authorize') throw new Error('Unexpected ChatGPT authorization URL')
          window.location.assign(target.href)
        })}>Continue with ChatGPT</Button>
        {data.connected && <form key={[data.active,data.model,data.enabled,data.scheduled].join('/')} className="space-y-3 text-sm" onSubmit={e => {
          e.preventDefault()
          const fields = new FormData(e.currentTarget)
          void action.run(async () => {
            await api(path + '/permissions', 'PUT', { included_only_confirmed: fields.has('enabled'), scheduled: fields.has('scheduled'), model: fields.get('model') || '' })
            connection.reload()
          }, 'ChatGPT permissions saved.')
        }}>
          <p>In {usage}, open this app and turn off credit use. The website cannot check this preference.</p>
          {Object.keys(data.models).length ? <label className="block">Model <select name="model" defaultValue={data.model}>
            {Object.entries(data.models).map(([id,label]) => <option key={id} value={id}>{label}</option>)}</select></label> : <p>No visible model was returned. Reconnect after checking plan access.</p>}
          <label className="block"><input type="checkbox" name="enabled" disabled={!data.model} defaultChecked={data.enabled} /> I turned off credit use and authorize analysis of listing text and verified profile facts.</label>
          <label className="block"><input type="checkbox" name="scheduled" defaultChecked={data.scheduled} /> Also allow the worker to run analysis while I am away.</label>
          {!data.worker_enabled && <p>Scheduled analysis also requires AI_BACKGROUND_ENABLED=true on the server.</p>}
          <Button disabled={action.busy}>Save permissions</Button>
        </form>}
        {data.active && <Button variant="ghost" disabled={action.busy} onClick={() => action.run(async () => {
          const result = await api<{revoked:boolean}>(path + '/disconnect', 'POST')
          connection.reload()
          if (!result.revoked) throw new Error('Disconnected locally. Remove access in ChatGPT usage settings to finish revocation.')
        }, 'ChatGPT disconnected.')}>Disconnect ChatGPT</Button>}
      </>)}
    {(connection.error || action.error) && <p role="alert" className="notice-error">{connection.error || action.error}</p>}
    {action.notice && <p role="status">{action.notice}</p>}
  </section>
}
