import { expect, test } from '@playwright/test'
import { PAGES, stateOf } from './accounts'

// Real pages with real data, for the README: npx playwright test --project=screenshots
test.use({ storageState: stateOf('admin') })
const OUT = process.env.SHOTS ?? '../docs/screenshots'
const name = (p: string) => (p === '/app' ? 'overview' : p.slice('/app/'.length))

for (const [path, title] of PAGES) {
  test(`screenshot ${title}`, async ({ page }) => {
    await page.goto(path)
    await expect(page.getByRole('heading', { level: 1, name: title })).toBeVisible()
    if (path === '/app/assistant') {
      await page.getByRole('button', { name: 'Why are night orders losing money?' }).click()
      await expect(page.getByText('Verified calculation')).toBeVisible()
    }
    await expect(page.getByRole('status', { name: 'Loading' })).toHaveCount(0)
    await page.waitForTimeout(400)
    await page.screenshot({ path: `${OUT}/${name(path)}.png`, fullPage: path !== '/app/assistant' })
  })
}
