import { render, screen, within } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { OverviewPage } from '../features/overview/OverviewPage'
import { MockDashboardRepository } from '../mocks/mockRepository'
import { dashboardFixture } from '../mocks/fixtures'

describe('mức phủ dữ liệu', () => {
  it('distinguishes small, incomplete, complete and absent coverage', async () => {
    const repository = new MockDashboardRepository(dashboardFixture)
    const page = await repository.getSummary({ range: repository.getDefaultSummaryRange() })
    const base = page.items[0]
    page.items = [
      { ...base, buildingId: 'small', coverage: 'partial', coverageRatio: 0.00243 },
      { ...base, buildingId: 'almost', coverage: 'partial', coverageRatio: 0.999 },
      { ...base, buildingId: 'complete', coverage: 'complete', coverageRatio: 1 },
      { ...base, buildingId: 'none', coverage: 'none', coverageRatio: 0 },
    ]
    vi.spyOn(repository, 'getSummary').mockResolvedValue(page)
    render(<OverviewPage repository={repository} />)
    const small = await screen.findByTestId('summary-small')
    expect(within(small).getByText('<1%')).toBeInTheDocument()
    expect(within(small).getByLabelText('Mức phủ <1%')).toBeInTheDocument()
    expect(within(screen.getByTestId('summary-almost')).getByText('<100%')).toBeInTheDocument()
    expect(within(screen.getByTestId('summary-complete')).getByText('100%')).toBeInTheDocument()
    expect(within(screen.getByTestId('summary-none')).getByLabelText('Mức phủ chưa có dữ liệu')).toBeInTheDocument()
  })
})
