import { describe, expect, it } from 'vitest'
import { MockDashboardRepository } from '../mocks/mockRepository'
import { dashboardFixture } from '../mocks/fixtures'

describe('AC-12 mock data boundaries', () => {
  it('keeps readings and alerts associated with the right building and device', async () => {
    const sourceReading = dashboardFixture.readings.data[dashboardFixture.readings.data.length - 1]
    const sourceAlert = dashboardFixture.alerts.data[0]
    const bReading = { ...sourceReading, message_id: '00000000-0000-4000-8000-000000000099', building_id: 'BLD-B', device_id: 'B-01' }
    const bAlert = { ...sourceAlert, alert_id: 'alert-b', message_id: bReading.message_id, building_id: 'BLD-B', device_id: 'B-01' }
    const repository = new MockDashboardRepository({
      ...dashboardFixture,
      readings: { ...dashboardFixture.readings, data: [...dashboardFixture.readings.data, bReading] },
      alerts: { ...dashboardFixture.alerts, data: [...dashboardFixture.alerts.data, bAlert] },
    })

    const range = repository.getDefaultHistoryRange()
    const [summaries, devicesA, devicesB, historyA, historyB, alertsA, alertsB] = await Promise.all([
      repository.getSummary({ range: repository.getDefaultSummaryRange() }),
      repository.getDevices({ buildingId: 'BLD-A' }),
      repository.getDevices({ buildingId: 'BLD-B' }),
      repository.getReadings({ deviceId: 'A-01', metric: 'power_kw', range }),
      repository.getReadings({ deviceId: 'B-01', metric: 'power_kw', range }),
      repository.getAlerts({ buildingId: 'BLD-A', deviceId: 'A-01' }),
      repository.getAlerts({ buildingId: 'BLD-B', deviceId: 'B-01' }),
    ])
    expect(summaries.items.map((item) => item.buildingId)).toEqual(['BLD-A', 'BLD-B'])
    expect(devicesA.items.every((device) => device.buildingId === 'BLD-A')).toBe(true)
    expect(devicesB.items.some((device) => device.deviceId === 'B-01' && device.buildingId === 'BLD-B')).toBe(true)
    expect(historyA.items.length).toBeGreaterThan(0)
    expect(historyA.items.every((reading) => reading.deviceId === 'A-01' && reading.buildingId === 'BLD-A')).toBe(true)
    expect(historyB.items).toHaveLength(1)
    expect(historyB.items[0]).toMatchObject({ deviceId: 'B-01', buildingId: 'BLD-B', messageId: bReading.message_id })
    expect(alertsA.items).toHaveLength(1)
    expect(alertsA.items[0]).toMatchObject({ deviceId: 'A-01', buildingId: 'BLD-A' })
    expect(alertsB.items).toHaveLength(1)
    expect(alertsB.items[0]).toMatchObject({ deviceId: 'B-01', buildingId: 'BLD-B', messageId: bReading.message_id })
    await expect(repository.getAlerts({ buildingId: 'BLD-B', deviceId: 'A-01' })).rejects.toMatchObject({ code: 'FILTER_MISMATCH', status: 422 })
  })
})
