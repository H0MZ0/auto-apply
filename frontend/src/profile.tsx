import { Loading } from './components/loading'
import { Plus, Save, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { api } from './api'
import { Button } from './components/ui/button'
import { useMutation, useResource } from './resources'

type Fact = {
  kind: 'name' | 'given_name' | 'family_name' | 'email' | 'phone' | 'github' | 'linkedin' | 'portfolio' | 'language' | 'work_authorization' | 'screening_answer' | 'location' | 'education' | 'availability' | 'skill' | 'project' | 'experience'
  value: string
  details: string
  verified: boolean
}
type Profile = {
  revision: number
  facts: Fact[]
  preferences: {
    weights: Record<string,number>
    blacklist: string[]
    salary_preference: string
    paid_only: boolean
    minimum_months: number
    preferred_max_months: number
    prefer_remote: boolean
    onsite_cities: string[]
    country: string
    languages: Array<'en' | 'fr'>
  }
}
const kinds: Fact['kind'][] = ['name', 'given_name', 'family_name', 'email', 'phone', 'github', 'linkedin', 'portfolio', 'language', 'work_authorization', 'screening_answer', 'location', 'education', 'availability', 'skill', 'project', 'experience']

function ProfileForm({ initial }: { initial: Profile }) {
  const [profile, setProfile] = useState(initial)
  const [blacklist, setBlacklist] = useState(initial.preferences.blacklist.join(", "))
  const [cities, setCities] = useState(initial.preferences.onsite_cities.join(', '))
  const [ids, setIds] = useState(() => initial.facts.map(() => crypto.randomUUID()))
  const mutation = useMutation()
  function updateFact(index: number, values: Partial<Fact>) {
    setProfile((current) => ({ ...current, facts: current.facts.map((fact, i) => i === index ? { ...fact, ...values } : fact) }))
  }
  function preference<K extends keyof Profile['preferences']>(key: K, value: Profile['preferences'][K]) {
    setProfile((current) => ({ ...current, preferences: { ...current.preferences, [key]: value } }))
  }
  return <form className="space-y-4" onSubmit={(event) => {
    event.preventDefault()
    void mutation.run(async () => {
      const saved = await api<Profile>('/profile', 'PUT', { ...profile, preferences: {
        ...profile.preferences, blacklist: blacklist.split(",").map(x => x.trim()).filter(Boolean), onsite_cities: cities.split(',').map((city) => city.trim()).filter(Boolean),
      } })
      setProfile(saved)
    }, 'Profile saved.')
  }}>
    <section className="panel space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="section-title">Candidate facts</h2>
        <Button type="button" variant="outline" onClick={() => {
          setIds([...ids, crypto.randomUUID()])
          setProfile({ ...profile, facts: [...profile.facts, { kind: 'skill', value: '', details: '', verified: false }] })
        }}><Plus aria-hidden /> Add fact</Button>
      </div>
      <p className="text-sm text-muted-ink">{['name','email','skill'].filter(kind => !profile.facts.some(f => f.verified && f.kind===kind)).map(kind => 'Verify '+kind).join(' · ') || 'Core candidate details verified'}</p>
      <label className="field-label">Import original CV (PDF, up to 1 MB)<input className="field" type="file" accept="application/pdf" onChange={event => {
        const file = event.target.files?.[0]
        if (!file) return
        void mutation.run(async () => {
          if(file.size > 1_000_000) throw new Error('Choose a PDF under 1 MB.')
          const bytes = new Uint8Array(await file.arrayBuffer())
          let raw = ''
          for(const byte of bytes) raw += String.fromCharCode(byte)
          const result = await api<{proposals:Fact[]}>('/documents/original','POST',{pdf_base64:btoa(raw)})
          const added = result.proposals.filter(p => !profile.facts.some(f => f.kind===p.kind && (f.kind==='email' || f.value.toLowerCase()===p.value.toLowerCase())))
          setProfile(cur => ({...cur, facts:[...cur.facts,...added]}))
          setIds(cur => [...cur,...added.map(() => crypto.randomUUID())])
        }, 'Original saved. Review the proposed facts and save your profile.')
      }} /></label>
      {profile.facts.length === 0 && <p className="empty">Add the facts you want to use in matching and documents.</p>}
      {profile.facts.map((fact, index) => <fieldset className="grid gap-3 rounded-lg border border-edge p-3 sm:grid-cols-[9rem_1fr_auto]" key={ids[index]}>
        <legend className="sr-only">Fact {index + 1}</legend>
        <label className="field-label">Type<select className="field" value={fact.kind} onChange={(event) =>
          updateFact(index, { kind: event.target.value as Fact['kind'], verified: false })}>
          {kinds.map((kind) => <option className="capitalize" key={kind} value={kind}>{kind.replaceAll('_', ' ')}</option>)}
        </select></label>
        <label className="field-label">Value<input className="field" required maxLength={160} value={fact.value}
          onChange={(event) => updateFact(index, { value: event.target.value, verified: false })} /></label>
        <Button type="button" variant="ghost" className="self-end" aria-label={`Remove fact ${index + 1}`} onClick={() => {
          setIds(ids.filter((_, i) => index !== i))
          setProfile({ ...profile, facts: profile.facts.filter((_, i) => index !== i) })
        }}><Trash2 aria-hidden /></Button>
        <label className="field-label sm:col-span-2">Details<textarea className="field" rows={2} maxLength={1200} value={fact.details}
          onChange={(event) => updateFact(index, { details: event.target.value, verified: false })} /></label>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={fact.verified} onChange={(event) =>
          updateFact(index, { verified: event.target.checked })} /> Verified</label>
      </fieldset>)}
    </section>
    <section className="panel space-y-4">
      <h2 className="section-title">Internship preferences</h2>
      <div className="grid gap-3 sm:grid-cols-3">
        <label className="field-label">Minimum months<input type="number" min={1} max={24} required className="field" value={profile.preferences.minimum_months}
          onChange={(event) => preference('minimum_months', event.target.valueAsNumber)} /></label>
        <label className="field-label">Preferred maximum<input type="number" min={1} max={24} required className="field" value={profile.preferences.preferred_max_months}
          onChange={(event) => preference('preferred_max_months', event.target.valueAsNumber)} /></label>
        <label className="field-label">Residence country code<input className="field" required pattern="[A-Z]{2}" value={profile.preferences.country}
          onChange={(event) => preference('country', event.target.value.toUpperCase())} /></label>
      </div>
      <label className="field-label">Company blacklist (comma separated)<input className="field" value={blacklist} onChange={e => setBlacklist(e.target.value)} /></label>
      <details><summary>Technical ranking weights</summary><p className="text-xs">Weights must total 100. Eligibility requirements still apply.</p><div className="grid gap-2 sm:grid-cols-3">{Object.entries(profile.preferences.weights ?? {}).map(([key,value])=>
        <label key={key} className="field-label">{key.replaceAll('_',' ')}<input type="number" className="field" min={0} max={100} value={value} onChange={e=>preference('weights',{...profile.preferences.weights,[key]:Number(e.target.value)})}/></label>)}</div></details>
      <label className="field-label">Compensation preference (owner note)<input className="field" value={profile.preferences.salary_preference} onChange={e => preference('salary_preference', e.target.value)} /></label>
      <label className="field-label">On-site and hybrid cities<input className="field" value={cities} onChange={(event) => setCities(event.target.value)} /></label>
      <div className="flex flex-wrap gap-5 text-sm">
        <label className="flex items-center gap-2"><input type="checkbox" checked={profile.preferences.paid_only} onChange={(event) => preference('paid_only', event.target.checked)} /> Paid only</label>
        <label className="flex items-center gap-2"><input type="checkbox" checked={profile.preferences.prefer_remote} onChange={(event) => preference('prefer_remote', event.target.checked)} /> Prioritize remote</label>
        {(['en', 'fr'] as const).map((lang) => <label className="flex items-center gap-2" key={lang}><input type="checkbox"
          checked={profile.preferences.languages.includes(lang)} onChange={(event) => preference('languages', event.target.checked
            ? [...profile.preferences.languages, lang] : profile.preferences.languages.filter((item) => item !== lang))} /> {lang === 'en' ? 'English' : 'French'}</label>)}
      </div>
    </section>
    {mutation.error && <p className="notice-error" role="alert">{mutation.error}</p>}
    {mutation.notice && <p className="text-sm text-muted-ink" role="status">{mutation.notice}</p>}
    <Button disabled={mutation.busy}><Save aria-hidden /> Save profile</Button>
  </form>
}

export function ProfilePage() {
  const result = useResource<Profile>('/profile')
  if (result.error) return <p role="alert" className="notice-error">{result.error}</p>
  return result.data ? <ProfileForm initial={result.data} /> : <Loading label="Loading profile…" />
}
