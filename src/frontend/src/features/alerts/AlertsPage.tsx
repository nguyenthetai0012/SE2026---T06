import { useCallback, useEffect, useState } from 'react'
import type { DashboardRepository } from '../../api/repository'
import type { Device } from '../../api/models'
import { formatDateTime, formatNumber } from '../../api/format'
import { AppLink } from '../../app/navigation'
import { PageTitle, QueryPanel } from '../../components/QueryPanel'
import { useDashboardQuery } from '../../components/useDashboardQuery'

export function AlertsPage({ repository }: { repository: DashboardRepository }) {
  const [buildingId, setBuildingId] = useState('')
  const [deviceId, setDeviceId] = useState('')
  const loadDevices = useCallback(async () => {
    const devices = new Map<string, Device>()
    const seen = new Set<string>()
    let nextCursor: string | null = null
    do {
      const page = await repository.getDevices({ buildingId: buildingId || undefined, cursor: nextCursor, limit: 100 })
      for (const device of page.items) {
        if (!buildingId || device.buildingId === buildingId) devices.set(device.deviceId, device)
      }
      nextCursor = page.meta.nextCursor
      if (nextCursor !== null) {
        if (seen.has(nextCursor)) throw new Error('Repeated device cursor')
        seen.add(nextCursor)
      }
    } while (nextCursor !== null)
    return [...devices.values()]
  }, [repository, buildingId])
  const devices = useDashboardQuery(`alert-devices:${buildingId}`, loadDevices)
  const filterKey = JSON.stringify([buildingId, deviceId])
  const [paging, setPaging] = useState<{ key: string; cursors: (string | null)[] }>({ key: filterKey, cursors: [null] })
  useEffect(() => { setPaging({ key: filterKey, cursors: [null] }) }, [filterKey])
  const cursors = paging.key === filterKey ? paging.cursors : [null]
  const cursor = cursors[cursors.length - 1]
  const load = useCallback(() => repository.getAlerts({ buildingId: buildingId || undefined, deviceId: deviceId || undefined, cursor }), [repository, buildingId, deviceId, cursor])
  const query = useDashboardQuery(`${filterKey}:${cursor ?? ''}`, load, cursor === null ? 15000 : undefined)
  const refresh = () => cursor === null ? query.retry() : setPaging({ key: filterKey, cursors: [null] })
  const nextPage = (next: string) => setPaging({ key: filterKey, cursors: [...cursors, next] })
  const previousPage = () => setPaging({ key: filterKey, cursors: cursors.slice(0, -1) })

  return (
    <section aria-labelledby="alerts-title">
      <PageTitle id="alerts-title" eyebrow="CẢNH BÁO" title="Bất thường được ghi nhận" />
      <div className="toolbar"><label className="filter-label">Tòa nhà <select aria-label="Lọc cảnh báo theo tòa nhà" value={buildingId} onChange={(event) => { setBuildingId(event.target.value); setDeviceId('') }}><option value="">Tất cả tòa nhà</option><option value="BLD-A">Tòa nhà A</option><option value="BLD-B">Tòa nhà B</option></select></label><label className="filter-label">Thiết bị <select aria-label="Lọc cảnh báo theo thiết bị" value={deviceId} disabled={devices.loading || devices.refreshing || !!devices.error} onChange={(event) => setDeviceId(event.target.value)}><option value="">Tất cả thiết bị</option>{devices.data?.map((device) => <option key={device.deviceId} value={device.deviceId}>{device.deviceId}</option>)}</select></label></div>
      {(devices.loading || devices.refreshing) && <p role="status">Đang tải danh sách thiết bị…</p>}
      {devices.error && <p role="alert">Không thể tải danh sách thiết bị. <button type="button" onClick={devices.retry}>Thử tải lại thiết bị</button></p>}
      <QueryPanel state={query} retry={query.retry} refresh={refresh} isEmpty={(page) => page.items.length === 0} emptyText="Không có cảnh báo trong phạm vi đã chọn.">
        {(page) => (
          <div className="alert-list">
            {page.items.map((alert) => (
              <article className="alert-card" key={alert.alertId} data-testid={`alert-${alert.alertId}`}>
                <div className="alert-symbol" aria-hidden="true">!</div>
                <div className="alert-content">
                  <div className="alert-meta"><span className="alert-label">CẢNH BÁO NGUỒN</span><span>Mã: {alert.alertId}</span></div>
                  <h2>{alert.description}</h2>
                  <div className="alert-measurements">
                    <div className="alert-measurement"><span>Giá trị ghi nhận</span><strong>{formatNumber(alert.value)} {alert.unit}</strong></div>
                    <div className="alert-measurement"><span>Ngưỡng tham chiếu</span><strong>{formatNumber(alert.threshold)} {alert.unit}</strong></div>
                  </div>
                  <p className="alert-metric">Thông số: {alert.metric}</p>
                  <div className="alert-details">
                    <div><span>Tòa nhà</span><strong>{alert.buildingId}</strong></div>
                    <div><span>Thiết bị</span><strong>{alert.deviceId}</strong></div>
                    <div><span>Thời điểm đo</span><strong>{formatDateTime(alert.eventTime)}</strong></div>
                    <div><span>Thời điểm phát hiện</span><strong>{formatDateTime(alert.detectedAt)}</strong></div>
                  </div>
                  <div className="alert-footer"><AppLink className="text-link" to={`/devices/${encodeURIComponent(alert.deviceId)}/history`}>Xem lịch sử liên quan →</AppLink></div>
                </div>
              </article>
            ))}
          </div>
        )}
      </QueryPanel>
      <nav aria-label="Phân trang" className="toolbar">
        <button type="button" disabled={cursors.length === 1 || query.loading} onClick={previousPage}>Trang trước</button>
        <span>Trang {cursors.length}</span>
        <button type="button" disabled={!query.data?.meta.nextCursor || query.loading || !!query.error} onClick={() => { if (query.data?.meta.nextCursor) nextPage(query.data.meta.nextCursor) }}>Trang tiếp</button>
      </nav>
    </section>
  )
}
