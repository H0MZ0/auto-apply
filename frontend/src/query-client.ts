import { QueryClient } from '@tanstack/react-query'

export const queries = new QueryClient({
  defaultOptions: { queries: { staleTime: 30_000, retry: false } },
})

export const sessionKey = ['session'] as const
export const resources = { queryKey: ['resource'] }
let sessionVersion = 0

export function currentSessionVersion() {
  return sessionVersion
}

export function setSession(authenticated: boolean) {
  sessionVersion++
  void queries.cancelQueries({ queryKey: sessionKey })
  queries.removeQueries(resources)
  queries.setQueryData(sessionKey, authenticated)
}
