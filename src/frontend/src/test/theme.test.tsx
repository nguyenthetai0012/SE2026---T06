import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, it, vi } from 'vitest'
import { renderDashboard } from './testUtils'

afterEach(() => {
  vi.unstubAllGlobals()
  delete document.documentElement.dataset.theme
})

it('switches to dark mode and restores the saved choice', async () => {
  const values = new Map<string, string>()
  vi.stubGlobal('localStorage', {
    getItem: (key: string) => values.get(key) ?? null,
    setItem: (key: string, value: string) => values.set(key, value),
  })
  const user = userEvent.setup()
  const view = renderDashboard()
  await screen.findByTestId('summary-BLD-A')
  await user.click(screen.getByRole('button', { name: 'Chuyển sang giao diện tối' }))
  expect(document.documentElement.dataset.theme).toBe('dark')
  expect(window.localStorage.getItem('app05-theme')).toBe('dark')
  view.unmount()
  renderDashboard()
  expect(screen.getByRole('button', { name: 'Chuyển sang giao diện sáng' })).toBeInTheDocument()
  expect(document.documentElement.dataset.theme).toBe('dark')
})
