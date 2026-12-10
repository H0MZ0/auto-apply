import { currentSessionVersion, queries, resources, setSession } from './query-client'

export class ApiError extends Error {
  constructor(public readonly status: number, message: string) {
    super(message)
  }
}

export async function api<T>(path: string, method = 'GET', body?: unknown, signal?: AbortSignal): Promise<T> {
  const version = currentSessionVersion()
  const response = await fetch(`/api${path}`, {
    method, signal,
    headers: body === undefined ? {} : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
    credentials: 'same-origin',
  })
  if (!response.ok) {
    if (response.status === 401 && path !== '/auth/login' && path !== '/auth/session'
        && version === currentSessionVersion() && !signal?.aborted) {
      setSession(false)
    }
    const data: { detail?: unknown } = await response.json().catch(() => ({}))
    const fields = Array.isArray(data.detail) ? data.detail.map(err => {
      const path = Array.isArray(err.loc) ? err.loc.filter((p: unknown) => p !== 'body').join('.') : ''
      return typeof err.msg === 'string' ? [path, err.msg].filter(Boolean).join(' · ') : ''
    }).filter(Boolean).slice(0, 5).join(' / ') : ''
    throw new ApiError(response.status, typeof data.detail === 'string' ? data.detail : fields || `Request failed (HTTP ${response.status})`)
  }
  if (method !== 'GET' && version === currentSessionVersion()) {
    void queries.invalidateQueries({ ...resources, refetchType: 'none' })
  }
  return response.json() as Promise<T>
}
