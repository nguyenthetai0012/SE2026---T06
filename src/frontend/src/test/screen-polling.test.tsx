import { act, fireEvent, render, screen } from '@testing-library/react'
import { HttpDashboardRepository } from '../api/httpRepository'
import { formatDateTime } from '../api/format'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { OverviewPage } from '../features/overview/OverviewPage'
import { DevicesPage } from '../features/devices/DevicesPage'
import { AlertsPage } from '../features/alerts/AlertsPage'
import { MockDashboardRepository } from '../mocks/mockRepository'
import { dashboardFixture } from '../mocks/fixtures'

afterEach(() => {
  vi.useRealTimers()
  vi.restoreAllMocks()
})

describe('polling on dashboard screens', () => {
  it('does not present fixed mock aggregates as data for a different range', async () => {
    const repository = new MockDashboardRepository(dashboardFixture)
    const page = await repository.getSummary({ range: { start: '2026-12-19T12:00:00Z', end: '2026-12-20T12:00:00Z' } })
    expect(page.items).toHaveLength(0)
  })

  it('moves the overview window to the latest 24 hours on every poll', async () => {
    const repository = new HttpDashboardRepository('http://api.test', async (input) => {
      const url = new URL(String(input))
      return Response.json({
        data: [],
        meta: { generated_at: url.searchParams.get('end'), start: url.searchParams.get('start'), end: url.searchParams.get('end'), next_cursor: null },
      })
    })
    const get = vi.spyOn(repository, 'getSummary')
    vi.useFakeTimers()
    vi.setSystemTime(new Date('2026-12-20T12:00:00.000Z'))
    const { unmount } = render(<OverviewPage repository={repository} />)
    await act(async () => {})
    expect(get).toHaveBeenLastCalledWith({ range: { start: '2026-12-19T12:00:00.000Z', end: '2026-12-20T12:00:00.000Z' } })
    await act(async () => { await vi.advanceTimersByTimeAsync(15000) })
    expect(get).toHaveBeenCalledTimes(2)
    expect(get).toHaveBeenLastCalledWith({ range: { start: '2026-12-19T12:00:15.000Z', end: '2026-12-20T12:00:15.000Z' } })
    expect(screen.getByTestId('summary-range')).toHaveTextContent(formatDateTime('2026-12-20T12:00:15.000Z'))
    unmount()
  })

  it('polls the first devices page but not the second', async () => {
    const repository = new MockDashboardRepository(dashboardFixture)
    const first = await repository.getDevices({ limit: 1 })
    const second = await repository.getDevices({ limit: 1, cursor: first.meta.nextCursor })
    const get = vi.spyOn(repository, 'getDevices').mockImplementation(async ({ cursor }) => cursor ? second : first)
    vi.useFakeTimers()
    const { unmount } = render(<DevicesPage repository={repository} />)
    await act(async () => {})
    await act(async () => { await vi.advanceTimersByTimeAsync(15000) })
    expect(get).toHaveBeenCalledTimes(2)
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Trang tiếp' })) })
    expect(get).toHaveBeenLastCalledWith(expect.objectContaining({ cursor: first.meta.nextCursor }))
    const count = get.mock.calls.length
    await act(async () => { await vi.advanceTimersByTimeAsync(30000) })
    expect(get).toHaveBeenCalledTimes(count)
    unmount()
  })

  it('polls the first alerts page but not the second', async () => {
    const firstAlert = dashboardFixture.alerts.data[0]
    const repository = new MockDashboardRepository({
      ...dashboardFixture,
      alerts: { ...dashboardFixture.alerts, data: [firstAlert, { ...firstAlert, alert_id: 'alert-0002' }] },
    })
    const first = await repository.getAlerts({ limit: 1 })
    const second = await repository.getAlerts({ limit: 1, cursor: first.meta.nextCursor })
    const devices = await repository.getDevices({})
    vi.spyOn(repository, 'getDevices').mockResolvedValue(devices)
    const get = vi.spyOn(repository, 'getAlerts').mockImplementation(async ({ cursor }) => cursor ? second : first)
    vi.useFakeTimers()
    const { unmount } = render(<AlertsPage repository={repository} />)
    await act(async () => {})
    await act(async () => { await vi.advanceTimersByTimeAsync(15000) })
    expect(get).toHaveBeenCalledTimes(2)
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Trang tiếp' })) })
    expect(get).toHaveBeenLastCalledWith(expect.objectContaining({ cursor: first.meta.nextCursor }))
    const count = get.mock.calls.length
    await act(async () => { await vi.advanceTimersByTimeAsync(30000) })
    expect(get).toHaveBeenCalledTimes(count)
    unmount()
  })
})
