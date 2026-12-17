import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { AlertsPage } from '../features/alerts/AlertsPage'
import { MockDashboardRepository } from '../mocks/mockRepository'
import { dashboardFixture } from '../mocks/fixtures'

describe('Alert device filter', () => {
  it('loads every device page and resets the selection when the building changes', async () => {
    const user = userEvent.setup()
    const repository = new MockDashboardRepository(dashboardFixture)
    const original = repository.getDevices.bind(repository)
    const getDevices = vi.spyOn(repository, 'getDevices').mockImplementation((query) => original({ ...query, limit: 1 }))
    const getAlerts = vi.spyOn(repository, 'getAlerts')
    render(<AlertsPage repository={repository} />)
    const select = screen.getByLabelText('Lọc cảnh báo theo thiết bị')
    await waitFor(() => expect(select).toBeEnabled())
    expect(within(select).getByRole('option', { name: 'B-01' })).toBeInTheDocument()
    expect(getDevices).toHaveBeenCalledWith(expect.objectContaining({ cursor: '1' }))
    await user.selectOptions(select, 'A-01')
    await user.selectOptions(screen.getByLabelText('Lọc cảnh báo theo tòa nhà'), 'BLD-B')
    await waitFor(() => expect(select).toBeEnabled())
    expect(select).toHaveValue('')
    expect(within(select).getByRole('option', { name: 'B-01' })).toBeInTheDocument()
    expect(within(select).queryByRole('option', { name: 'A-01' })).not.toBeInTheDocument()
    await waitFor(() => expect(getAlerts).toHaveBeenLastCalledWith(expect.objectContaining({ buildingId: 'BLD-B', deviceId: undefined, cursor: null })))
  })

  it('reports a device loading failure and retries without disabling alerts', async () => {
    const user = userEvent.setup()
    const repository = new MockDashboardRepository(dashboardFixture)
    const original = repository.getDevices.bind(repository)
    let fail = true
    vi.spyOn(repository, 'getDevices').mockImplementation((query) => {
      if (query.buildingId === 'BLD-B' && fail) {
        fail = false
        return Promise.reject(new Error('test'))
      }
      return original(query)
    })
    render(<AlertsPage repository={repository} />)
    await waitFor(() => expect(screen.getByLabelText('Lọc cảnh báo theo thiết bị')).toBeEnabled())
    await user.selectOptions(screen.getByLabelText('Lọc cảnh báo theo tòa nhà'), 'BLD-B')
    expect(await screen.findByText(/Không thể tải danh sách thiết bị/)).toBeInTheDocument()
    expect(screen.getByLabelText('Lọc cảnh báo theo thiết bị')).toBeDisabled()
    await user.click(screen.getByRole('button', { name: 'Thử tải lại thiết bị' }))
    await waitFor(() => expect(screen.getByLabelText('Lọc cảnh báo theo thiết bị')).toBeEnabled())
    expect(screen.getByRole('option', { name: 'B-01' })).toBeInTheDocument()
  })

  it('ignores a late response from the previously selected building', async () => {
    const user = userEvent.setup()
    const repository = new MockDashboardRepository(dashboardFixture)
    const original = repository.getDevices.bind(repository)
    let release!: () => void
    const delayed = new Promise<void>((resolve) => { release = resolve })
    vi.spyOn(repository, 'getDevices').mockImplementation(async (query) => {
      if (query.buildingId === 'BLD-A') await delayed
      return original(query)
    })
    render(<AlertsPage repository={repository} />)
    await waitFor(() => expect(screen.getByLabelText('Lọc cảnh báo theo thiết bị')).toBeEnabled())
    const building = screen.getByLabelText('Lọc cảnh báo theo tòa nhà')
    await user.selectOptions(building, 'BLD-A')
    await user.selectOptions(building, 'BLD-B')
    await waitFor(() => expect(screen.getByLabelText('Lọc cảnh báo theo thiết bị')).toBeEnabled())
    release()
    await waitFor(() => expect(screen.getByRole('option', { name: 'B-01' })).toBeInTheDocument())
    expect(screen.queryByRole('option', { name: 'A-01' })).not.toBeInTheDocument()
  })
})
