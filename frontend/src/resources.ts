import { useState } from 'react'
import { skipToken, useQuery } from '@tanstack/react-query'
import { api } from './api'

export function errorText(error: unknown) {
  return error instanceof Error ? error.message : 'Something went wrong'
}

export function useResource<T>(path: string | null) {
  const result = useQuery({
    queryKey: ['resource', path],
    queryFn: path === null ? skipToken : ({ signal }) => api<T>(path, 'GET', undefined, signal),
  })
  return {
    data: result.data,
    error: result.error ? errorText(result.error) : undefined,
    loading: result.isLoading,
    reload: () => { void result.refetch() },
  }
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
