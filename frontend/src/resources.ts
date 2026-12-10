import { useEffect, useState } from 'react'
import { api } from './api'

export function errorText(error: unknown) {
  return error instanceof Error ? error.message : 'Something went wrong'
}

export function useResource<T>(path: string | null) {
  const [revision, setRevision] = useState(0)
  const [result, setResult] = useState<{ path: string; revision: number; data?: T; error?: string }>()
  useEffect(() => {
    if (!path) return
    let current = true
    api<T>(path).then((data) => {
      if (current) setResult({ path, revision, data })
    }).catch((err) => {
      if (current) setResult({ path, revision, error: errorText(err) })
    })
    return () => { current = false }
  }, [path, revision])
  const selected = result?.path === path && result.revision === revision ? result : undefined
  return { data: selected?.data, error: selected?.error, loading: Boolean(path && !selected),
           reload: () => setRevision((value) => value + 1) }
}
