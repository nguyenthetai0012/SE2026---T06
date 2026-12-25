// Lượt nghiệm thu trên stack Compose thật (cổng 8080): MQTT → DB → API → Dashboard,
// offline/hồi phục trên cùng một tab và ảnh bốn màn hình.
// Cần: dev.py init, up, seed trên volume mới. Kết quả ghi vào build/acceptance/.
import { chromium } from 'playwright-core'
import assert from 'node:assert/strict'
import { execFileSync, spawn } from 'node:child_process'
import { mkdirSync, writeFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

const root = fileURLToPath(new URL('../../../', import.meta.url))
const out = `${root}build/acceptance`
const base = 'http://127.0.0.1:8080'
const log = []
const note = (line) => {
  const text = `${new Date().toISOString()} ${line}`
  log.push(text)
  console.log(text)
}
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms))
const api = async (path) => {
  const response = await fetch(`${base}/api/v1${path}`)
  assert.equal(response.status, 200, path)
  return (await response.json()).data
}
const sql = (query) => execFileSync('docker', [
  'compose', '--project-name', 'app05-ngoc-qa', '--env-file', '.env', '-f', 'infrastructure/docker/compose.yml',
  'exec', '-T', 'db', 'psql', '-XAt', '-v', 'ON_ERROR_STOP=1', '-U', 'app05_qa', '-d', 'app05_qa', '-c', query,
], { cwd: root, encoding: 'utf8' }).trim().split('\n').filter(Boolean).map((row) => row.split('|'))
const simulator = (...args) => {
  const child = spawn('python3', ['tools/scripts/dev.py', 'simulator', ...args], { cwd: root, stdio: 'inherit' })
  return new Promise((resolve, reject) => {
    child.on('error', reject)
    child.on('exit', (code) => (code === 0 ? resolve() : reject(new Error(`simulator ${args.join(' ')} exit ${code}`))))
  })
}
const device = async (id) => (await api('/devices')).find((item) => item.device_id === id)

async function until(check, label, timeoutMs) {
  const end = Date.now() + timeoutMs
  while (Date.now() < end) {
    if (await check()) return
    await sleep(2000)
  }
  throw new Error(`Hết thời gian chờ: ${label}`)
}

async function main() {
  mkdirSync(out, { recursive: true })
  assert.equal(sql('SELECT count(*) FROM readings')[0][0], '0', 'cần database mới')
  await simulator('--mode', 'normal', '--cycles', '1', '--seed', '42')
  await until(async () => sql('SELECT count(*) FROM readings')[0][0] === '6', '6 readings', 30000)
  note('normal: 6 readings trong DB')
  await sleep(70000) // sang phút khác để scenario sau không trùng khóa thời gian

  const browser = await chromium.launch({ executablePath: '/usr/bin/google-chrome', headless: true, args: ['--no-sandbox'] })
  try {
    const page = await browser.newPage({ viewport: { width: 1280, height: 900 } })
    const failures = []
    page.on('pageerror', (error) => failures.push(error.message))
    page.on('response', (response) => { if (response.status() >= 400) failures.push(`HTTP ${response.status()}: ${response.url()}`) })
    let loads = 0
    page.on('load', () => { loads += 1 })

    await page.goto(`${base}/devices`)
    const pill = (id) => page.getByTestId(`device-${id}`).locator('.status-pill').innerText()
    const shot = (name) => page.screenshot({ path: `${out}/${name}.png`, fullPage: true })
    await page.getByTestId('device-A-02').waitFor()
    const before = Date.parse((await device('A-02')).last_seen)

    const offline = simulator('--mode', 'offline', '--cycles', '5', '--devices', '2', '--seed', '42')
    offline.catch(() => {}) // lỗi được ném lại ở await bên dưới
    await until(async () => Date.parse((await device('A-02')).last_seen) > before, 'A-02 gửi lần đầu', 120000)
    await until(async () => (await pill('A-02')) === 'Đang hoạt động', 'A-02 online', 30000)
    const first = await device('A-02')
    note(`A-02 online, last_seen=${first.last_seen}`)
    await shot('1-devices-a02-online')

    await until(async () => (await pill('A-02')) === 'Ngoại tuyến', 'A-02 offline trên tab', 260000)
    const lost = await device('A-02')
    assert.equal(lost.status, 'offline')
    assert.equal(lost.last_seen, first.last_seen)
    assert.equal(await pill('A-01'), 'Đang hoạt động')
    note('A-02 Ngoại tuyến trên cùng tab; A-01 vẫn Đang hoạt động')
    await shot('2-devices-a02-offline')

    await until(async () => (await pill('A-02')) === 'Đang hoạt động', 'A-02 online lại trên tab', 150000)
    const back = await device('A-02')
    assert.ok(Date.parse(back.last_seen) > Date.parse(first.last_seen))
    assert.equal(loads, 1, 'tab không được tải lại')
    note(`A-02 online lại không tải lại trang, last_seen=${back.last_seen}`)
    await shot('3-devices-a02-recovered')
    await offline

    await until(async () => sql('SELECT count(*) FROM readings')[0][0] === '20', '20 readings', 30000)
    const rows = sql('SELECT message_id, device_id, metric, value, extract(epoch FROM event_time) FROM readings')
    const range = `start=${encodeURIComponent(new Date(Date.now() - 3600e3).toISOString().replace(/\.\d+Z/, 'Z'))}` +
      `&end=${encodeURIComponent(new Date(Date.now() + 600e3).toISOString().replace(/\.\d+Z/, 'Z'))}`
    const fromApi = []
    for (const id of ['A-01', 'A-02', 'B-01']) {
      for (const metric of ['power_kw', 'energy_kwh']) {
        fromApi.push(...await api(`/devices/${id}/readings?metric=${metric}&${range}&limit=100`))
      }
    }
    const key = (id, deviceId, metric, value, seconds) => [id, deviceId, metric, Number(value), Number(seconds)].join('|')
    assert.deepEqual(
      fromApi.map((r) => key(r.message_id, r.device_id, r.metric, r.value, Date.parse(r.event_time) / 1000)).sort(),
      rows.map((r) => key(...r)).sort(),
    )
    note(`đối chiếu DB = API: ${rows.length} readings (message_id, thiết bị, metric, giá trị, event_time)`)
    const alertIds = sql('SELECT alert_id FROM alerts').map((r) => r[0]).sort()
    assert.deepEqual((await api('/alerts?limit=100')).map((a) => String(a.alert_id)).sort(), alertIds)
    note(`đối chiếu DB = API: ${alertIds.length} cảnh báo`)

    await page.goto(`${base}/`)
    await page.getByTestId('summary-BLD-A').waitFor()
    await shot('4-overview')
    await page.goto(`${base}/devices/A-01/history`)
    await page.locator('table tbody tr').first().waitFor()
    await shot('5-history-A-01')
    await page.goto(`${base}/alerts`)
    await page.locator('[data-testid^="alert-"], .state-empty').first().waitFor()
    await shot('6-alerts')
    assert.deepEqual(failures, [])
    note('PASS')
  } finally {
    await browser.close()
    writeFileSync(`${out}/log.txt`, `${log.join('\n')}\n`)
  }
}

main().catch((error) => {
  console.error(error)
  process.exitCode = 1
})
