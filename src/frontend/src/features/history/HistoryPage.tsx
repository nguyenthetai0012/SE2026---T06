import { useCallback, useEffect, useState } from 'react'
import type { Metric } from '../../api/dto'
import type { DashboardRepository } from '../../api/repository'
import type { Reading, TimeRange } from '../../api/models'
import { formatDateTime, formatNumber } from '../../api/format'
import { AppLink } from '../../app/navigation'
import { PageTitle, QueryPanel, TimeRangeForm } from '../../components/QueryPanel'
import { useDashboardQuery } from '../../components/useDashboardQuery'

export function HistoryPage({ repository, deviceId }: { repository: DashboardRepository; deviceId: string }) {
  const [metric, setMetric] = useState<Metric>('power_kw')
  const [range, setRange] = useState(() => repository.getDefaultHistoryRange())
  const filterKey = JSON.stringify([deviceId, metric, range.start, range.end])
  const [paging, setPaging] = useState<{ key: string; cursors: (string | null)[] }>({ key: filterKey, cursors: [null] })
  useEffect(() => { setPaging({ key: filterKey, cursors: [null] }) }, [filterKey])
  const cursors = paging.key === filterKey ? paging.cursors : [null]
  const cursor = cursors[cursors.length - 1]
  const load = useCallback(() => repository.getReadings({ deviceId, metric, range, limit: 100, cursor }), [repository, deviceId, metric, range, cursor])
  const query = useDashboardQuery(`${filterKey}:${cursor ?? ''}`, load)
  const refresh = () => cursor === null ? query.retry() : setPaging({ key: filterKey, cursors: [null] })
  const nextPage = (next: string) => setPaging({ key: filterKey, cursors: [...cursors, next] })
  const previousPage = () => setPaging({ key: filterKey, cursors: cursors.slice(0, -1) })

  return (
    <section aria-labelledby="history-title">
      <PageTitle id="history-title" eyebrow="LỊCH SỬ CẢM BIẾN" title={`Lịch sử · ${deviceId}`} description="Trục thời gian dùng thời điểm đo; dữ liệu đến trễ và sai thứ tự được gắn cờ theo phản hồi nguồn." action={<AppLink className="button button-quiet" to="/devices">← Danh sách thiết bị</AppLink>} />
      <div className="toolbar history-toolbar"><label className="filter-label">Thông số <select aria-label="Chọn thông số" value={metric} onChange={(event) => setMetric(event.target.value as Metric)}><option value="power_kw">Công suất</option><option value="energy_kwh">Điện năng</option></select></label><TimeRangeForm key={`${deviceId}-${metric}`} initial={range} onApply={setRange} /></div>
      <QueryPanel state={query} retry={query.retry} refresh={refresh} isEmpty={(page) => page.items.length === 0} emptyText="Không có bản ghi phù hợp với thiết bị, thông số và khoảng thời gian đã chọn.">
        {(page) => <HistoryResults readings={page.items} nextCursor={page.meta.nextCursor} range={range} />}
      </QueryPanel>
      <nav aria-label="Phân trang" className="toolbar">
        <button type="button" disabled={cursors.length === 1 || query.loading} onClick={previousPage}>Trang trước</button>
        <span>Trang {cursors.length}</span>
        <button type="button" disabled={!query.data?.meta.nextCursor || query.loading || !!query.error} onClick={() => { if (query.data?.meta.nextCursor) nextPage(query.data.meta.nextCursor) }}>Trang tiếp</button>
      </nav>
    </section>
  )
}

function HistoryResults({ readings, nextCursor, range }: { readings: Reading[]; nextCursor: string | null; range: TimeRange }) {
  return (
    <>
      <div className="history-summary"><span>{readings.length} điểm dữ liệu trong trang hiện tại</span>{nextCursor && <span className="pagination-note">Còn dữ liệu chưa tải · cursor được nguồn cung cấp</span>}</div>
      <div className="chart-card"><div className="chart-heading"><div><p className="eyebrow">DIỄN BIẾN</p><h2>Giá trị theo thời điểm đo</h2></div><span className="unit-tag">{readings[0]?.unit ?? ''}</span></div><HistoryChart readings={readings} range={range} /></div>
      <div className="table-wrap"><table><caption>Bảng dữ liệu cảm biến, giữ nguyên đơn vị và cờ do nguồn cung cấp</caption><thead><tr><th scope="col">Thời điểm đo</th><th scope="col">Giá trị</th><th scope="col">Thời điểm nhận</th><th scope="col">Chất lượng dữ liệu</th></tr></thead><tbody>
        {readings.map((reading) => <tr key={reading.messageId}><td>{formatDateTime(reading.eventTime)}</td><td><strong>{formatNumber(reading.value)}</strong> {reading.unit}</td><td>{formatDateTime(reading.receivedAt)}</td><td><div className="flag-list">{reading.isLate && <span className="flag flag-late">Đến trễ</span>}{reading.isOutOfOrder && <span className="flag flag-order">Sai thứ tự nhận</span>}{!reading.isLate && !reading.isOutOfOrder && <span className="muted-label">Bình thường</span>}</div></td></tr>)}
      </tbody></table></div>
      <p className="synthetic-note">Mẫu hiển thị giữ thứ tự dữ liệu do repository trả về; giao diện không sửa cờ late/out-of-order.</p>
    </>
  )
}

function HistoryChart({ readings, range }: { readings: Reading[]; range: TimeRange }) {
  if (readings.length === 0) return null
  const values = readings.map((reading) => reading.value)
  const low = Math.min(...values)
  const high = Math.max(...values)
  const span = high - low || 1
  const startMs = Date.parse(range.start)
  const endMs = Date.parse(range.end)
  const duration = endMs - startMs
  const xFor = (eventTime: string) => duration > 0
    ? 8 + Math.max(0, Math.min(1, (Date.parse(eventTime) - startMs) / duration)) * 84
    : 50
  const points = readings.map((reading) => {
    const x = xFor(reading.eventTime)
    const y = 82 - ((reading.value - low) / span) * 62
    return `${x},${y}`
  }).join(' ')
  return (
    <div className="chart-layout">
      <span className="chart-max">{formatNumber(high)}</span>
      <svg className="line-chart" role="img" aria-label={`Biểu đồ ${readings.length} điểm dữ liệu, đơn vị ${readings[0].unit}`}>
        <line x1="6%" y1="20%" x2="94%" y2="20%" className="chart-gridline" /><line x1="6%" y1="51%" x2="94%" y2="51%" className="chart-gridline" /><line x1="6%" y1="82%" x2="94%" y2="82%" className="chart-gridline" />
        {/* polyline không nhận đơn vị %, nên đặt trong svg lồng được kéo giãn theo cả hai chiều. */}
        <svg width="100%" height="100%" viewBox="0 0 100 100" preserveAspectRatio="none" overflow="visible">
          <polyline points={points} className="chart-line" />
        </svg>
        {readings.map((reading) => {
          const x = xFor(reading.eventTime)
          const y = 82 - ((reading.value - low) / span) * 62
          return <circle key={reading.messageId} cx={`${x}%`} cy={`${y}%`} r="4" className={reading.isLate ? 'chart-point chart-point-late' : 'chart-point'}><title>{`${formatDateTime(reading.eventTime)} · ${formatNumber(reading.value)} ${reading.unit}${reading.isLate ? ' · đến trễ' : ''}`}</title></circle>
        })}
      </svg>
      <span className="chart-min">{formatNumber(low)}</span>
      <div className="chart-axis"><span>{formatDateTime(range.start)}</span><span>{formatDateTime(range.end)}</span></div>
    </div>
  )
}

export function historyRange(query: TimeRange): string {
  return `${query.start}/${query.end}`
}
