import { act, renderHook } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { useDashboardQuery } from '../components/useDashboardQuery'

afterEach(() => {
  vi.useRealTimers()
  vi.restoreAllMocks()
})

describe('dashboard polling', () => {
  it('waits until a request finishes, pauses while hidden, and stops on unmount', async () => {
    vi.useFakeTimers()
    let visible = true
    vi.spyOn(document, 'visibilityState', 'get').mockImplementation(() => visible ? 'visible' : 'hidden')
    let resolve!: (value: string) => void
    const load = vi.fn().mockImplementationOnce(() => new Promise<string>((done) => { resolve = done })).mockResolvedValue('ok')
    const { unmount } = renderHook(() => useDashboardQuery('overview', load, 15000))
    expect(load).toHaveBeenCalledTimes(1)
    await act(async () => { await vi.advanceTimersByTimeAsync(30000) })
    expect(load).toHaveBeenCalledTimes(1)
    await act(async () => { resolve('ok') })
    await act(async () => { await vi.advanceTimersByTimeAsync(15000) })
    expect(load).toHaveBeenCalledTimes(2)
    visible = false
    act(() => document.dispatchEvent(new Event('visibilitychange')))
    await act(async () => { await vi.advanceTimersByTimeAsync(30000) })
    expect(load).toHaveBeenCalledTimes(2)
    visible = true
    act(() => document.dispatchEvent(new Event('visibilitychange')))
    await act(async () => { await vi.advanceTimersByTimeAsync(15000) })
    expect(load).toHaveBeenCalledTimes(3)
    unmount()
    await act(async () => { await vi.advanceTimersByTimeAsync(30000) })
    expect(load).toHaveBeenCalledTimes(3)
  })

  it('does not poll when disabled for later pages', async () => {
    vi.useFakeTimers()
    const load = vi.fn().mockResolvedValue('ok')
    const { unmount } = renderHook(() => useDashboardQuery('page-2', load))
    await act(async () => { await vi.advanceTimersByTimeAsync(60000) })
    expect(load).toHaveBeenCalledTimes(1)
    unmount()
  })
})
