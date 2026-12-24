import { useEffect, useState } from 'react'
import type { DashboardRepository, DataMode } from '../api/repository'
import { createDashboardRepository, getDataMode, getMockScenarioFromLocation } from '../api/repository'
import { AlertsPage } from '../features/alerts/AlertsPage'
import { DevicesPage } from '../features/devices/DevicesPage'
import { HistoryPage } from '../features/history/HistoryPage'
import { OverviewPage } from '../features/overview/OverviewPage'
import { AppLink, useRoute } from './navigation'

const scenarioLabels: Record<string, string> = {
  normal: 'Dữ liệu mẫu',
  empty: 'Rỗng thành công',
  'error-once': 'Lỗi một lần rồi thành công',
  'error-refresh': 'Tải mới lỗi, giữ dữ liệu cũ',
  delayed: 'Tải chậm',
  zero: 'Điện năng bằng 0',
  'null-energy': 'Chưa có điện năng',
}

export function App({ repository: suppliedRepository }: { repository?: DashboardRepository }) {
  const [repository, setRepository] = useState<DashboardRepository | null>(suppliedRepository ?? null)
  const [theme, setTheme] = useState<'light' | 'dark'>(() => {
    try { return window.localStorage.getItem('app05-theme') === 'dark' ? 'dark' : 'light' } catch { return 'light' }
  })
  const route = useRoute()

  useEffect(() => {
    document.documentElement.dataset.theme = theme
    try { window.localStorage.setItem('app05-theme', theme) } catch { /* Storage may be disabled. */ }
  }, [theme])

  useEffect(() => {
    if (suppliedRepository) {
      setRepository(suppliedRepository)
      return
    }
    let active = true
    void createDashboardRepository().then((instance) => { if (active) setRepository(instance) })
    return () => { active = false }
  }, [suppliedRepository])

  if (!repository) return <main className="app-boot" role="status">Đang khởi tạo Dashboard…</main>

  const active = route.page === 'overview' ? 'overview' : route.page === 'devices' ? 'devices' : route.page
  const mode = getDataMode()

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <AppLink to="/" className="brand-lockup"><span className="brand-symbol">C</span><span><strong>Campus</strong><small>ENERGY MONITOR</small></span></AppLink>
        <p className="nav-label">KHUÔN VIÊN</p>
        <nav aria-label="Điều hướng chính" className="main-nav">
          <AppLink to="/" className={active === 'overview' ? 'nav-link active' : 'nav-link'} aria-current={active === 'overview' ? 'page' : undefined}><span className="nav-icon">◫</span>Tổng quan</AppLink>
          <AppLink to="/devices" className={active === 'devices' ? 'nav-link active' : 'nav-link'} aria-current={active === 'devices' ? 'page' : undefined}><span className="nav-icon">▦</span>Thiết bị</AppLink>
          <AppLink to="/devices/A-01/history" className={active === 'history' ? 'nav-link active' : 'nav-link'} aria-current={active === 'history' ? 'page' : undefined}><span className="nav-icon">⌁</span>Lịch sử</AppLink>
          <AppLink to="/alerts" className={active === 'alerts' ? 'nav-link active' : 'nav-link'} aria-current={active === 'alerts' ? 'page' : undefined}><svg className="nav-icon bell-icon" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9ZM10 20h4" /></svg>Cảnh báo</AppLink>
        </nav>
        <div className="sidebar-bottom"><span className="connection-dot" /><div><strong>{mode === 'mock' ? 'Chế độ minh họa' : 'Nguồn dữ liệu'}</strong><small>{mode === 'mock' ? 'Dữ liệu mô phỏng' : 'Đọc từ API'}</small></div></div>
      </aside>

      <div className="main-column">
        <header className="topbar"><div className="breadcrumb"><span>APP-05</span><span aria-hidden="true">/</span><strong>Smart Campus Energy</strong></div><div className="topbar-actions"><button className="theme-toggle" type="button" aria-label={theme === 'dark' ? 'Chuyển sang giao diện sáng' : 'Chuyển sang giao diện tối'} aria-pressed={theme === 'dark'} onClick={() => setTheme((current) => current === 'light' ? 'dark' : 'light')}>{theme === 'dark' ? '☀ Sáng' : '☾ Tối'}</button><span className="timezone-chip">◷ &nbsp; Asia/Ho_Chi_Minh</span>{mode === 'mock' && import.meta.env.DEV && <MockScenarioPicker />}</div></header>
        <main className="main-content">
          {route.page === 'overview' && <OverviewPage repository={repository} />}
          {route.page === 'devices' && <DevicesPage key={route.buildingId ?? 'all'} repository={repository} initialBuildingId={route.buildingId} />}
          {route.page === 'history' && <HistoryPage key={route.deviceId} repository={repository} deviceId={route.deviceId} />}
          {route.page === 'alerts' && <AlertsPage repository={repository} />}
        </main>
        <footer className="app-footer"><span>APP-05 · Smart Campus Energy Dashboard</span><span>{mode === 'mock' ? 'Dữ liệu mô phỏng cho phát triển Frontend' : 'Dữ liệu từ API'}</span></footer>
      </div>
    </div>
  )
}

function MockScenarioPicker() {
  const value = getMockScenarioFromLocation() ?? import.meta.env.VITE_MOCK_SCENARIO ?? 'normal'
  function changeScenario(next: string) {
    const url = new URL(window.location.href)
    if (next === 'normal') url.searchParams.delete('demo')
    else url.searchParams.set('demo', next)
    window.location.assign(url)
  }
  return (
    <label className="scenario-picker">Tình huống <select aria-label="Tình huống dữ liệu minh họa" value={value} onChange={(event) => changeScenario(event.target.value)}>
      {Object.entries(scenarioLabels).map(([key, label]) => <option value={key} key={key}>{label}</option>)}
    </select></label>
  )
}

export type { DataMode }
