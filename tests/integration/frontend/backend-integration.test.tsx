import { render, screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { HttpDashboardRepository } from '../../../src/frontend/src/api/httpRepository'
import { DevicesPage } from '../../../src/frontend/src/features/devices/DevicesPage'

const apiUrl = import.meta.env.VITE_TEST_API_URL

if (process.env.CI && !apiUrl) {
  throw new Error('VITE_TEST_API_URL is required in CI')
}

describe.runIf(Boolean(apiUrl))('Frontend against real Backend and PostgreSQL', () => {
  it('renders seeded devices and reads the other API endpoints', async () => {
    const repository = new HttpDashboardRepository(apiUrl)
    render(<DevicesPage repository={repository} initialBuildingId="BLD-A" />)
    const card = await screen.findByTestId('device-A-01')
    expect(within(card).getByText(/BLD-A/)).toBeInTheDocument()
    expect(within(card).getByText('Ngoại tuyến')).toBeInTheDocument()
    expect(await screen.findByTestId('device-A-02')).toBeInTheDocument()
    expect(screen.queryByTestId('device-B-01')).not.toBeInTheDocument()

    const range = { start: '2026-10-27T00:00:00Z', end: '2026-10-27T01:00:00Z' }
    const [summary, readings, alerts] = await Promise.all([
      repository.getSummary({ range }),
      repository.getReadings({ deviceId: 'A-01', metric: 'power_kw', range, limit: 100 }),
      repository.getAlerts({ buildingId: 'BLD-A' }),
    ])
    expect(summary.items.map((item) => item.buildingId)).toEqual(['BLD-A', 'BLD-B'])
    expect(summary.items[0].energyKwh).toBe(0.6)
    expect(readings.items).toHaveLength(2)
    expect(alerts.items.length).toBeGreaterThan(0)

    const firstPage = await repository.getReadings({ deviceId: 'A-01', metric: 'power_kw', range, limit: 1 })
    expect(firstPage.items).toHaveLength(1)
    expect(firstPage.meta.nextCursor).toBeTruthy()
    const secondPage = await repository.getReadings({ deviceId: 'A-01', metric: 'power_kw', range, limit: 1, cursor: firstPage.meta.nextCursor })
    expect(secondPage.items).toHaveLength(1)
    expect(secondPage.items[0].messageId).not.toBe(firstPage.items[0].messageId)
    expect(secondPage.meta.nextCursor).toBeNull()
  })
})
