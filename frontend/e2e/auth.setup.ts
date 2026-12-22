import { mkdirSync } from 'node:fs'
import { expect, test } from '@playwright/test'
import { ACCOUNTS, PASSWORD, stateOf } from './accounts'

mkdirSync('.auth', { recursive: true })
for (const role of Object.keys(ACCOUNTS) as (keyof typeof ACCOUNTS)[]) {
  test(`sign in as ${role}`, async ({ request }) => {
    const r = await request.post('/api/v1/auth/login', { data: { email: ACCOUNTS[role], password: PASSWORD } })
    expect(r.ok(), await r.text()).toBeTruthy()
    await request.storageState({ path: stateOf(role) })
  })
}
