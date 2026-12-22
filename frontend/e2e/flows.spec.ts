import { readFileSync } from 'node:fs'
import { expect, type Page, test } from '@playwright/test'
import { ACCOUNTS, PASSWORD, stateOf } from './accounts'

const card = (page: Page, name: string) => page.getByRole('button', { name: new RegExp(`^${name}: `) })
const settled = (page: Page) => expect(page.getByRole('status', { name: 'Loading' })).toHaveCount(0)

test.describe('without a session', () => {
  test('sign in with the keyboard, then sign out', async ({ page }) => {
    await page.goto('/app/reports')
    await page.getByLabel('Email').fill(ACCOUNTS.cfo)
    await page.getByLabel('Password', { exact: true }).fill('not the password')
    await page.keyboard.press('Enter')
    await expect(page.getByRole('alert')).toHaveText('Email or password is incorrect.')
    await page.getByLabel('Password', { exact: true }).fill(PASSWORD)
    await page.keyboard.press('Enter')
    await expect(page.getByRole('heading', { level: 1, name: 'Reports and CFO Memo' })).toBeVisible()
    await page.getByRole('button', { name: 'Account' }).click()
    await page.getByRole('dialog').getByRole('button', { name: 'Sign out' }).click()
    await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible()
    expect((await page.request.get('/api/v1/dashboard/kpis')).status()).toBe(401)
  })
})

test.describe('dashboard', () => {
  test.use({ storageState: stateOf('admin') })

  test('real numbers, filters, drill-down and reset', async ({ page }) => {
    await page.goto('/app')
    await expect(card(page, 'Delivered orders')).toHaveAccessibleName(/173,726/)
    await expect(card(page, 'Margin per order')).toHaveAccessibleName(/₹77\.13/)
    await page.getByRole('region', { name: 'Filters' }).getByRole('button', { name: 'Night' }).click()
    await expect(card(page, 'Delivered orders')).toHaveAccessibleName(/29,343/)
    await expect(card(page, 'Margin per order')).toHaveAccessibleName(/-₹21\.52/)
    // City to store
    await page.getByRole('button', { name: 'Show City ranking as table' }).click()
    await page.getByRole('button', { name: 'Show Hyderabad' }).click()
    await expect(page.getByRole('heading', { name: 'Stores in Hyderabad' })).toBeVisible()
    await expect(card(page, 'Margin per order')).toHaveAccessibleName(/-₹52\.14/)
    // The selection survives moving to another page and a reload
    await page.getByRole('link', { name: 'Orders Analytics' }).click()
    await expect(card(page, 'Delivered orders')).toHaveAccessibleName(/5,061/)
    await page.reload()
    await expect(card(page, 'Delivered orders')).toHaveAccessibleName(/5,061/)
    await page.getByRole('button', { name: 'Reset', exact: true }).click()
    await expect(card(page, 'Delivered orders')).toHaveAccessibleName(/173,726/)
  })

  test('week to day and hour to orders', async ({ page }) => {
    await page.goto('/app/orders')
    await page.getByRole('button', { name: 'Show Trend as table' }).click()
    await page.getByRole('button', { name: 'Show days of week 9', exact: true }).click()
    await expect(page.getByRole('region', { name: 'Trend' }).getByRole('row')).toHaveCount(8) // header + 7 days
    await page.getByRole('button', { name: 'Show Hour of day as table' }).click()
    await page.getByRole('button', { name: 'Show orders at 02:00' }).click()
    const first = page.getByRole('region', { name: 'Orders', exact: true }).getByRole('row').nth(1)
    await expect(first).toContainText(/ 02:\d\d/)
    await expect(first).toContainText('night')
  })

  test('chart click drills down', async ({ page }) => {
    await page.goto('/app/cities')
    await settled(page)
    const chart = page.getByRole('img', { name: 'Margin per order by city' })
    const box = (await chart.boundingBox())!
    await page.mouse.click(box.x + box.width * 0.3, box.y + 32)
    await expect(page.getByText(/Stores in Bengaluru\. Four/)).toBeVisible()
  })

  test('empty selection, and saved views', async ({ page }) => {
    await page.goto('/app')
    await page.getByRole('button', { name: 'Hour filter' }).click()
    await page.getByLabel('From').selectOption('04:00')
    await page.getByLabel('Until end of').selectOption('05:00')
    await page.keyboard.press('Escape')
    await expect(page.getByText('No orders match these filters').first()).toBeVisible()
    const name = `Early hours ${Date.now()}`
    await page.getByRole('button', { name: 'Saved views' }).click()
    await page.getByLabel('Name of the view').fill(name)
    await page.getByRole('button', { name: 'Save', exact: true }).click()
    await expect(page.getByRole('button', { name, exact: true })).toBeVisible()
    await page.keyboard.press('Escape')
    await page.getByRole('button', { name: 'Reset', exact: true }).click()
    await page.getByRole('button', { name: 'Saved views' }).click()
    await page.getByRole('button', { name, exact: true }).click()
    await expect(page.getByRole('button', { name: 'Hour filter' })).toContainText('04:00 to 06:00')
    await page.getByRole('button', { name: `Delete view ${name}` }).click()
    await expect(page.getByRole('button', { name, exact: true })).toHaveCount(0)
  })

  test('exports the filtered selection', async ({ page }) => {
    await page.goto('/app/orders')
    await page.getByRole('region', { name: 'Filters' }).getByRole('button', { name: 'Night' }).click()
    await expect(page.getByText('of 29,343', { exact: false }).first()).toBeVisible()
    const waiting = page.waitForEvent('download')
    await page.getByRole('button', { name: 'Export CSV' }).click()
    const file = await waiting
    expect(file.suggestedFilename()).toBe('zippto_orders.csv')
    const lines = readFileSync(await file.path(), 'utf8').trim().split(/\r?\n/)
    expect(lines).toHaveLength(29_344)
    expect(lines.slice(1).every((l) => l.includes(',night,'))).toBeTruthy()
  })

  test('server failure is explained and can be retried', async ({ page }) => {
    let broken = true
    await page.route('**/dashboard/kpis**', (r) => (broken ? r.fulfill({ status: 500, contentType: 'application/json', body: '{"error":{"code":"x","message":"Internal server error"}}' }) : r.continue()))
    await page.goto('/app')
    await expect(page.getByText('Internal server error')).toBeVisible()
    broken = false
    await page.getByRole('button', { name: 'Try again' }).first().click()
    await expect(card(page, 'Delivered orders')).toBeVisible()
  })

  test('scenario, SQL and assistant', async ({ page }) => {
    await page.goto('/app/scenarios')
    await expect(page.getByRole('region', { name: 'Scenario comparison' })).toContainText('-₹364,262')
    await page.getByRole('slider', { name: 'Store operating cost' }).fill('-20')
    await expect(page.getByRole('region', { name: 'Scenario comparison' })).not.toContainText('-₹364,262')

    await page.goto('/app/sql')
    await page.getByRole('button', { name: 'Run' }).click()
    await expect(page.getByRole('region', { name: 'Query result' }).getByRole('row')).toHaveCount(9)
    await page.getByLabel('SQL query').fill('drop table analytics.dim_city')
    await page.getByRole('button', { name: 'Run' }).click()
    await expect(page.getByRole('alert')).toContainText('Only SELECT queries are allowed.')

    await page.goto('/app/assistant')
    await page.getByLabel('Your question').fill('What happens if rider costs increase by 10%?')
    await page.keyboard.press('Enter')
    await expect(page.getByText('-INR 801,703')).toBeVisible()
    await expect(page.getByText('This is a model of night delivery only, not an observation.')).toBeVisible()
    await page.getByLabel('Your question').fill('Who will win the cricket match?')
    await page.keyboard.press('Enter')
    await expect(page.getByText(/I cannot answer this one|The data cannot answer/)).toBeVisible()
  })

  test('CFO memo downloads as PDF', async ({ page }) => {
    await page.goto('/app/reports')
    await expect(page.getByRole('heading', { name: 'Recommendation' })).toBeVisible()
    const waiting = page.waitForEvent('download')
    await page.getByRole('button', { name: 'PDF' }).click()
    const file = await waiting
    expect(file.suggestedFilename()).toBe('zippto_cfo-memo.pdf')
    expect(readFileSync(await file.path()).subarray(0, 5).toString()).toBe('%PDF-')
  })
})

test.describe('growth manager', () => {
  test.use({ storageState: stateOf('growth') })
  test('sees no financial data', async ({ page }) => {
    await page.goto('/app')
    await expect(card(page, 'Delivered orders')).toBeVisible()
    await settled(page)
    await expect(page.getByText('Contribution margin')).toHaveCount(0)
    await expect(page.getByRole('link', { name: 'Unit Economics' })).toHaveCount(0)
    await page.goto('/app/unit-economics')
    await expect(page.getByText('Your role does not include this page.')).toBeVisible()
    expect((await page.request.get('/api/v1/analytics/unit-economics/summary')).status()).toBe(403)
  })
})
