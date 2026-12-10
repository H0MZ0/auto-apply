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
  const selected = result?.path === path ? result : undefined
  const loading = Boolean(path && selected?.revision !== revision)
  return { data: selected?.data, error: loading ? undefined : selected?.error, loading,
           reload: () => setRevision((value) => value + 1) }
}

export function useMutation() {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  async function run(action: () => Promise<void>, success = '') {
    setBusy(true)
    setError('')
    setNotice('')
    try {
      await action()
      setNotice(success)
    } catch (err) {
      setError(errorText(err))
    } finally {
      setBusy(false)
    }
  }
  return { run, busy, error, notice }
}
