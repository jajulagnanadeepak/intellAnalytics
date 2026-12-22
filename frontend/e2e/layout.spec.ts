import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'
import { PAGES, stateOf } from './accounts'

test.use({ storageState: stateOf('admin') })
for (const [path, title] of PAGES) {
  test(`${title} fits the screen and is accessible`, async ({ page }) => {
    const problems: string[] = []
    page.on('pageerror', (e) => problems.push(e.message))
    page.on('console', (m) => m.type() === 'error' && problems.push(m.text()))
    page.on('response', (r) => r.url().includes('/api/') && r.status() >= 400 && problems.push(`${r.status()} ${r.url()}`))
    await page.goto(path)
    await expect(page.getByRole('heading', { level: 1, name: title })).toBeVisible()
    await expect(page.getByRole('status', { name: 'Loading' })).toHaveCount(0)
    // Wide content must scroll inside its own panel, never the page.
    // Against the requested width: on a phone the browser widens innerWidth to fit content that is too wide.
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width)
    const axe = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa']).analyze()
    expect(axe.violations.map((v) => `${v.id}: ${v.nodes.slice(0, 3).map((n) => `${n.target.join(' ')} ${n.any[0]?.message ?? ''}`).join(' | ')}`)).toEqual([])
    expect(problems).toEqual([])
  })
}

test('light theme is readable and remembered', async ({ page }) => {
  await page.goto('/app')
  await page.getByRole('button', { name: 'Use light theme' }).click()
  await page.reload()
  await expect(page.locator('html')).not.toHaveClass(/dark/)
  await expect(page.getByRole('status', { name: 'Loading' })).toHaveCount(0)
  const axe = await new AxeBuilder({ page }).withRules(['color-contrast']).analyze()
  expect(axe.violations.flatMap((v) => v.nodes.map((n) => `${n.target.join(' ')} ${n.any[0]?.message}`))).toEqual([])
})

test('navigation works on this screen size', async ({ page, isMobile }) => {
  await page.goto('/app')
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  const menu = page.getByRole('button', { name: 'Open navigation' })
  if (await menu.isVisible()) await menu.click()
  await page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'Unit Economics' }).click()
  await expect(page.getByRole('heading', { level: 1, name: 'Unit Economics' })).toBeVisible()
  if (isMobile) {
    await page.getByRole('button', { name: /^Filters/ }).click()
    await page.getByRole('dialog', { name: 'Filters' }).getByRole('button', { name: 'Night' }).click()
    await page.getByRole('button', { name: 'Show results' }).click()
    await expect(page.getByRole('button', { name: 'Filters (1)' })).toBeVisible()
  }
})
