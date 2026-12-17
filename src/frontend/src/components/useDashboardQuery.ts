import { useCallback, useEffect, useState } from 'react'
import { RepositoryError } from '../api/repository'

export interface QueryState<T> {
  data?: T
  loading: boolean
  refreshing: boolean
  error?: RepositoryError
}

export function useDashboardQuery<T>(key: string, load: () => Promise<T>, pollMs?: number) {
  const [revision, setRevision] = useState(0)
  const [state, setState] = useState<QueryState<T> & { key: string }>({ key, loading: true, refreshing: false })

  useEffect(() => {
    let active = true
    let finished = false
    let timer: ReturnType<typeof setTimeout> | undefined
    const schedule = () => {
      if (timer !== undefined) clearTimeout(timer)
      timer = undefined
      if (active && finished && pollMs && document.visibilityState === 'visible') {
        timer = setTimeout(() => setRevision((current) => current + 1), pollMs)
      }
    }
    const onVisibilityChange = () => schedule()
    if (pollMs) document.addEventListener('visibilitychange', onVisibilityChange)
    setState((current) => ({
      key,
      data: current.key === key ? current.data : undefined,
      loading: current.key !== key || current.data === undefined,
      refreshing: current.key === key && current.data !== undefined,
      error: undefined,
    }))
    void load().then((data) => {
      if (active) setState({ key, data, loading: false, refreshing: false })
    }).catch((error: unknown) => {
      if (!active) return
      const repositoryError = error instanceof RepositoryError
        ? error
        : new RepositoryError('Không thể tải dữ liệu. Vui lòng thử lại.', 'NETWORK_ERROR', 'unknown')
      setState((current) => ({
        key,
        data: current.key === key ? current.data : undefined,
        loading: false,
        refreshing: false,
        error: repositoryError,
      }))
    }).finally(() => {
      finished = true
      schedule()
    })
    return () => {
      active = false
      if (timer !== undefined) clearTimeout(timer)
      if (pollMs) document.removeEventListener('visibilitychange', onVisibilityChange)
    }
  }, [key, load, revision, pollMs])

  const retry = useCallback(() => setRevision((current) => current + 1), [])
  const current = state.key === key ? state : { key, loading: true, refreshing: false }
  return { ...current, retry }
}
