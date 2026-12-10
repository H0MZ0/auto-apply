export type Language = 'en' | 'fr'
export type Workplace = 'remote' | 'hybrid' | 'onsite'
export type Eligibility = 'eligible' | 'review' | 'excluded'

export type Job = {
  source: { kind: string; key: string; company: string }
  url: string
  title: string
  description: string
  location: string | null
  workplace: Workplace | null
  eligible_countries: string[] | null
  paid: boolean | null
  duration_min: number | null
  duration_max: number | null
  duration_months: number | null
  evidence: Record<string, string>
}
export type Verification = {
  evidence_url: string
  evidence: string
  paid: boolean | null
  duration_months: number | null
  workplace: Workplace | null
  location: string | null
  eligible_countries: string[] | null
}
export type Listing = {
  preparation?: {status:string;detail:string|null;application_id:number|null;delivery:string|null;recipient:string|null;published_instruction:string|null} | null
  observations?: {field:string;value:unknown;method:string;source_url:string;observed_at:string;evidence:string|null;conflict:boolean}[]
  source_revision: string
  id: number
  job: Job
  match: {
    status: Eligibility
    score: number
    factors: Record<string, number>
    matching_skills: string[]
    missing_skills: string[]
    reasons: string[]
    analysis: { role?:string;role_quote?:string;summary: string; risks: string[]; requirements: {kind:string; quote:string}[] } | null
  }
  verification: Verification | null
}
export type Application = {
  gmail_thread_id: string | null
  manual_only: boolean
  queue_reason: string | null
  destination_quote: string | null
  id: number
  posting_id: number | null
  url: string
  title: string
  company: string
  status: string
  created_at: string
  submitted_at: string | null
  cv_id: number | null
  email_id: number | null
  recipient: string | null
  recipient_evidence: string | null
}
export type DocumentVersion = {
  stale: boolean
  id: number
  posting_id: number | null
  profile_revision: number
  kind: 'cv' | 'email' | 'cover_letter' | 'original_cv'
  language: Language
  content_type: string
  created_at: string
}
export const statusName = (value: string) => value.replaceAll('_', ' ')
export const localDate = (value: string) => new Intl.DateTimeFormat('en-GB', {
  dateStyle: 'medium', timeStyle: 'short', timeZone: 'Africa/Casablanca',
}).format(new Date(value))
