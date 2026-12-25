// Kiểm Dashboard đã build, phục vụ bởi container Nginx của Compose (cổng 8080).
// Cần stack đang chạy và đã có một chu kỳ Simulator.
import { chromium } from 'playwright-core'
import assert from 'node:assert/strict'

const base = 'http://127.0.0.1:8080'

async function main() {
  const browser = await chromium.launch({ executablePath: '/usr/bin/google-chrome', headless: true, args: ['--no-sandbox'] })
  let page
  try {
    page = await browser.newPage()
    const failures = []
    page.on('pageerror', (error) => failures.push(error.message))
    page.on('requestfailed', (request) => {
      const reason = request.failure()?.errorText
      if (reason !== 'net::ERR_ABORTED') failures.push(`${reason}: ${request.url()}`)
    })
    page.on('response', (response) => {
      if (response.status() >= 400) failures.push(`HTTP ${response.status()}: ${response.url()}`)
    })

    await page.goto(`${base}/`)
    await page.getByTestId('summary-BLD-A').waitFor()
    await page.getByTestId('summary-BLD-B').waitFor()

    await page.goto(`${base}/devices`)
    await page.getByTestId('device-A-01').waitFor()
    await page.getByTestId('device-B-01').waitFor()
    await page.getByLabel('Lọc theo tòa nhà').selectOption('BLD-A')
    await page.waitForFunction(() => !document.querySelector('[data-testid="device-B-01"]'))

    // Mở thẳng URL con: kiểm cả cấu hình SPA fallback của Nginx.
    await page.goto(`${base}/devices/A-01/history`)
    await page.locator('table tbody tr').first().waitFor()
    // Vùng vẽ phải trải theo chiều ngang của biểu đồ, khớp với nhãn thời gian bên dưới.
    const ratio = await page.locator('.line-chart').evaluate((svg) =>
      svg.querySelector('.chart-gridline').getBoundingClientRect().width / svg.getBoundingClientRect().width)
    assert.ok(ratio > 0.8, `vùng vẽ chỉ chiếm ${ratio.toFixed(2)} chiều ngang`)

    await page.goto(`${base}/alerts`)
    await page.locator('[data-testid^="alert-"], .state-empty').first().waitFor()
    assert.equal(await page.locator('.state-error').count(), 0)

    assert.deepEqual(failures, [])
    console.log('Compose Nginx Dashboard: overview, filtered devices, history with readings and alerts loaded.')
  } catch (error) {
    if (page) console.error('Visible page:', await page.locator('body').innerText())
    throw error
  } finally {
    await browser.close()
  }
}

main().catch((error) => {
  console.error(error)
  process.exitCode = 1
})
