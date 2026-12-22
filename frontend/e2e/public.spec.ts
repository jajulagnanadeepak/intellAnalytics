import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'
import { ACCOUNTS, PASSWORD } from './accounts'

// Pages anyone can open, on every screen size the layout project runs.
const PUBLIC: [string, string][] = [['/', 'Turn Delivery Data Into Profitable Decisions.'], ['/login', 'Sign in'], ['/register', 'Create your account'], ['/forgot-password', 'Reset your password'], ['/terms', 'Terms of use'], ['/privacy', 'Privacy notice']]

for (const [path, title] of PUBLIC) {
  test(`public page ${path} fits the screen and is accessible`, async ({ page }) => {
    const problems: string[] = []
    page.on('pageerror', (e) => problems.push(e.message))
    page.on('console', (m) => m.type() === 'error' && !m.text().includes('401') && problems.push(m.text()))
    await page.goto(path)
    await expect(page.getByRole('heading', { level: 1, name: title })).toBeVisible()
    // Against the requested width: on a phone the browser widens innerWidth to fit content that is too wide.
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width)
    const axe = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa']).analyze()
    expect(axe.violations.map((v) => `${v.id}: ${v.nodes.slice(0, 3).map((n) => n.target.join(' ')).join(' | ')}`)).toEqual([])
    expect(problems).toEqual([])
  })
}

test('a protected page asks for sign-in and returns to it afterwards', async ({ page }) => {
  await page.goto('/app/cities')
  await expect(page).toHaveURL(/\/login\?next=%2Fapp%2Fcities/)
  await page.getByLabel('Email').fill(ACCOUNTS.analyst)
  await page.getByLabel('Password', { exact: true }).fill(PASSWORD)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('heading', { level: 1, name: 'City Performance' })).toBeVisible()
  await page.goto('/login')
  await expect(page).toHaveURL(/\/app$/) // signed in: the sign-in page is skipped
})

test('sign up creates a viewer who sees only the overview', async ({ page }) => {
  const email = `e2e.viewer.${Date.now()}@example.com`
  await page.goto('/register')
  await page.getByLabel('Full name').fill('E2E Viewer')
  await page.getByLabel('Work email').fill(email)
  await page.getByLabel('Password', { exact: true }).fill('An e2e test passphrase 1')
  await page.getByLabel('Confirm password', { exact: true }).fill('An e2e test passphrase 1')
  await page.getByRole('checkbox').check()
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect(page.getByRole('heading', { level: 1, name: 'Executive Overview' })).toBeVisible()
  await expect(page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'Unit Economics' })).toHaveCount(0)
  expect((await page.request.get('/api/v1/analytics/unit-economics/summary')).status()).toBe(403)
  // The same address cannot be registered twice
  await page.context().clearCookies()
  await page.goto('/register')
  await page.getByLabel('Full name').fill('Again')
  await page.getByLabel('Work email').fill(email)
  await page.getByLabel('Password', { exact: true }).fill('An e2e test passphrase 1')
  await page.getByLabel('Confirm password', { exact: true }).fill('An e2e test passphrase 1')
  await page.getByRole('checkbox').check()
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect(page.getByText('An account with this email already exists. Sign in instead.')).toBeVisible()
})
