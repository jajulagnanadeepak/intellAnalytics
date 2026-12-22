import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { App, createClient, routes } from '@/app'
import { Rich } from '@/components/rich'
import { authMessage, passwordStrength } from '@/pages/auth'
import { ApiError } from '@/lib/api'
import type { Kpi, User } from '@/lib/types'
import { DEFAULTS, pick, useFilters } from '@/stores/filters'

/** The real application on a scripted server. Numbers here are test inputs, not product data. */
const USER: User = { id: 1, email: 'a@b.co', full_name: 'Ada Byron', role: 'admin', role_label: 'Administrator', areas: ['overview', 'finance', 'experiment', 'customers', 'forecast', 'data', 'reports', 'assistant', 'admin'], is_active: true, last_login_at: null }
const OPTIONS = {
  cities: ['Bengaluru', 'Mumbai'], stores: [{ store_id: 'SMUM00', city: 'Mumbai', night_enabled: true }, { store_id: 'SBEN00', city: 'Bengaluru', night_enabled: true }], weeks: [{ week: 9, start: '2026-09-28', end: '2026-10-04', since_launch: true }],
  cohorts: [9], groups: ['free_delivery', 'control'], first_date: '2026-08-03', last_date: '2026-11-22', launch_date: '2026-09-28',
}
const kpi = (value: number | null): Kpi => ({
  key: 'margin_per_order', name: 'Margin per order', unit: 'inr', value, numerator: value === null ? null : value * 100, denominator: 100, previous: 50, change: -20, change_unit: 'pct', higher_is_better: true,
  definition: 'Average margin of one order.', formula: 'contribution margin / delivered orders', numerator_label: 'Contribution margin', denominator_label: 'Delivered orders', source: 'analytics.mart_order_360',
})
type Reply = { status?: number; body?: unknown; delay?: number }
type Handler = (url: URL, init: RequestInit) => Reply | undefined

function serve(handler: Handler, user: User | null = USER) {
  const calls: URL[] = []
  vi.stubGlobal('fetch', async (input: string, init: RequestInit = {}) => {
    const url = new URL(input, 'http://x')
    url.pathname = url.pathname.replace('/api/v1', '')
    calls.push(url)
    const own = handler(url, init)
    const reply: Reply = own ?? (url.pathname === '/auth/me' ? (user ? { body: user } : { status: 401, body: {} }) : url.pathname === '/dashboard/options' ? { body: { data: OPTIONS } }
      : url.pathname === '/views' ? { body: [] } : { status: 503, body: { error: { code: 'data_not_ready', message: 'Not scripted' } } })
    if (reply.delay) await new Promise((r) => setTimeout(r, reply.delay))
    return new Response(reply.status === 204 ? null : JSON.stringify(reply.body ?? {}), { status: reply.status ?? 200 })
  })
  return calls
}
function open(path: string) {
  const client = createClient()
  client.setDefaultOptions({ queries: { ...client.getDefaultOptions().queries, retry: false } })
  render(<App client={client} router={createMemoryRouter(routes, { initialEntries: [path] })} />)
  return userEvent.setup()
}
const kpis = (value: number | null = 40, empty = false) => ({ body: { data: { kpis: [kpi(value)], empty, comparison_period: { from: '2026-08-03', to: '2026-09-27' }, cost_basis: { key: 'full', note: 'Every store-night counts.' } } } })

afterEach(() => { vi.unstubAllGlobals(); useFilters.setState(DEFAULTS) })

describe('sign-in', () => {
  it('shows the reason for a failed sign-in, then opens the application', async () => {
    let good = false
    serve((u) => (u.pathname === '/auth/login' ? (good ? { body: USER } : { status: 401, body: { error: { message: 'Email or password is incorrect.' } } }) : undefined), null)
    const user = open('/app/settings')
    await user.type(await screen.findByLabelText('Email'), 'a@b.co')
    await user.type(screen.getByLabelText('Password'), 'wrong')
    await user.click(screen.getByRole('button', { name: 'Sign in' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Email or password is incorrect.')
    good = true
    await user.click(screen.getByRole('button', { name: 'Sign in' }))
    expect(await screen.findByRole('heading', { name: 'Settings', level: 1 }, { timeout: 15_000 })).toBeInTheDocument()
  }, 30_000)

  it('returns to sign-in when the session ends', async () => {
    serve((u) => (u.pathname === '/dashboard/kpis' ? { status: 401, body: {} } : undefined))
    open('/app/orders')
    expect(await screen.findByRole('heading', { name: 'Sign in' }, { timeout: 15_000 })).toBeInTheDocument()
  }, 30_000)
})

describe('public pages and accounts', () => {
  it('shows the landing page without a session and links to sign-up', async () => {
    serve(() => undefined, null)
    open('/')
    expect(await screen.findByRole('heading', { level: 1, name: 'Turn Delivery Data Into Profitable Decisions.' })).toBeInTheDocument()
    expect(screen.getAllByRole('link', { name: 'Get started' })[0]).toHaveAttribute('href', '/register')
    expect(screen.queryByRole('link', { name: 'Open dashboard' })).not.toBeInTheDocument()
  })

  it('sends old addresses to the application, and the application to sign-in', async () => {
    serve(() => undefined, null)
    open('/orders')
    expect(await screen.findByRole('heading', { name: 'Sign in' }, { timeout: 15_000 })).toBeInTheDocument()
  }, 30_000)

  it('checks the sign-up form before sending it, then opens the overview', async () => {
    const calls = serve((u) => (u.pathname === '/auth/config' ? { body: { registration_open: true, min_password_length: 12, session_hours: 8, password_reset: 'administrator' } }
      : u.pathname === '/auth/register' ? { status: 201, body: { ...USER, role: 'viewer', areas: ['overview'] } } : undefined), null)
    const user = open('/register')
    await user.click(await screen.findByRole('button', { name: 'Create account' }))
    expect(screen.getByText('Enter your name.')).toBeInTheDocument()
    expect(screen.getByText('Accept the terms to create an account.')).toBeInTheDocument()
    expect(calls.some((c) => c.pathname === '/auth/register')).toBe(false)
    await user.type(screen.getByLabelText('Full name'), 'Ada Byron')
    await user.type(screen.getByLabelText('Work email'), 'ada@example.com')
    await user.type(screen.getByLabelText('Password'), 'a long passphrase 1')
    await user.type(screen.getByLabelText('Confirm password'), 'a long passphrase 2')
    await user.click(screen.getByRole('checkbox'))
    await user.click(screen.getByRole('button', { name: 'Create account' }))
    expect(screen.getByText('The passwords do not match.')).toBeInTheDocument()
    await user.clear(screen.getByLabelText('Confirm password'))
    await user.type(screen.getByLabelText('Confirm password'), 'a long passphrase 1')
    await user.click(screen.getByRole('button', { name: 'Create account' }))
    expect(await screen.findByRole('heading', { level: 1, name: 'Executive Overview' }, { timeout: 15_000 })).toBeInTheDocument()
  }, 30_000)

  it('shows and hides the password', async () => {
    serve(() => undefined, null)
    const user = open('/login')
    const field = await screen.findByLabelText('Password')
    expect(field).toHaveAttribute('type', 'password')
    await user.click(screen.getByRole('button', { name: 'Show password' }))
    expect(field).toHaveAttribute('type', 'text')
  })

  it('never shows raw server failures on the sign-in pages', () => {
    expect(authMessage(new ApiError(500, 'internal_error', 'Traceback: psycopg.OperationalError'))).toBe('Something went wrong on our side. Try again in a minute.')
    expect(authMessage(new ApiError(503, 'database_unavailable', 'The service is temporarily unavailable. Try again in a minute.'))).toMatch(/temporarily unavailable/)
    expect(authMessage(new ApiError(401, 'not_authenticated', 'Email or password is incorrect.'))).toBe('Email or password is incorrect.')
  })

  it('rates passwords', () => {
    expect(passwordStrength('short').score).toBe(1)
    expect(passwordStrength('abcdefghijkl').score).toBe(1 + 0 + 0 + 0)
    expect(passwordStrength('Correct-Horse-Battery-9').score).toBe(4)
  })
})

describe('access', () => {
  it('hides and blocks pages outside the role', async () => {
    const calls = serve(() => undefined, { ...USER, areas: ['overview', 'assistant'] })
    open('/app/sql')
    expect(await screen.findByText('Your role does not include this page.')).toBeInTheDocument()
    const nav = screen.getByRole('navigation', { name: 'Main' })
    expect(within(nav).getByText('Orders Analytics')).toBeInTheDocument()
    expect(within(nav).queryByText('SQL Explorer')).not.toBeInTheDocument()
    expect(calls.some((c) => c.pathname.startsWith('/sql'))).toBe(false)
  }, 30_000)
})

describe('dashboard states', () => {
  it('sends every filter to the server and resets', async () => {
    const calls = serve((u) => (u.pathname === '/dashboard/kpis' ? kpis() : undefined))
    const user = open('/app/orders')
    const last = () => calls.filter((c) => c.pathname === '/dashboard/kpis').at(-1)!.searchParams
    await waitFor(() => expect(last().get('date_from')).toBe('2026-09-28'), { timeout: 15_000 })
    const bar = screen.getByRole('region', { name: 'Filters' })
    await user.click(within(bar).getByRole('button', { name: 'Night' }))
    await waitFor(() => expect(last().get('period')).toBe('night'))
    await user.click(within(bar).getByRole('button', { name: /City filter/ }))
    await user.click(await screen.findByRole('checkbox', { name: 'Mumbai' }))
    await waitFor(() => expect(last().getAll('city')).toEqual(['Mumbai']))
    await user.keyboard('{Escape}')
    await user.selectOptions(within(bar).getByLabelText('Experiment group filter'), 'control')
    await waitFor(() => expect(last().get('group')).toBe('control'))
    await user.click(within(bar).getByRole('button', { name: 'Reset' }))
    await waitFor(() => expect(within(bar).queryByRole('button', { name: 'Reset' })).not.toBeInTheDocument())
    expect(pick(useFilters.getState())).toEqual(DEFAULTS)
  }, 40_000)

  it('opens the calculation behind a KPI', async () => {
    serve((u) => (u.pathname === '/dashboard/kpis' ? kpis(-21.52) : u.pathname === '/dashboard/orders' ? { body: { data: { columns: ['order_id'], rows: [{ order_id: 'O1' }], total: 1, limit: 8, offset: 0 } } } : undefined))
    const user = open('/app')
    await user.click(await screen.findByRole('button', { name: /Margin per order: -₹21.52/ }, { timeout: 15_000 }))
    const dialog = await screen.findByRole('dialog', { name: 'Margin per order' })
    expect(dialog).toHaveTextContent('contribution margin / delivered orders')
    expect(dialog).toHaveTextContent('-₹2,152.00 (contribution margin) ÷ 100 (delivered orders)')
    expect(await within(dialog).findByText('O1')).toBeInTheDocument()
  }, 30_000)

  it('explains an empty selection', async () => {
    serve((u) => (u.pathname === '/dashboard/kpis' ? kpis(null, true) : undefined))
    open('/app')
    expect(await screen.findByText('No orders match these filters', {}, { timeout: 15_000 })).toBeInTheDocument()
  }, 30_000)

  it('shows an error with a way to retry, without breaking the page', async () => {
    let fail = true
    serve((u) => (u.pathname === '/dashboard/kpis' ? (fail ? { status: 503, body: { error: { message: 'The warehouse is being replaced.' } } } : kpis()) : undefined))
    const user = open('/app/orders')
    const alert = (await screen.findByText('The warehouse is being replaced.', {}, { timeout: 15_000 })).closest('[role=alert]') as HTMLElement
    fail = false
    await user.click(within(alert).getByRole('button', { name: 'Try again' }))
    expect(await screen.findByRole('heading', { name: 'Orders Analytics' })).toBeInTheDocument()
    await waitFor(() => expect(screen.queryByText('The warehouse is being replaced.')).not.toBeInTheDocument())
  }, 30_000)

  it('tells the user when a slow answer is still coming', async () => {
    serve((u) => (u.pathname === '/dashboard/kpis' ? { ...kpis(), delay: 6000 } : undefined))
    open('/app')
    expect((await screen.findAllByText(/Still calculating/, {}, { timeout: 15_000 })).length).toBeGreaterThan(0)
  }, 30_000)
})

describe('assistant', () => {
  const answer = { status: 'answered', engine: 'language_model', answer: 'Mumbai had 5 orders.', facts: [], interpretation: [], calculation: [], evidence: [{ title: 'Orders', sql: 'select 5', columns: ['n'], rows: [{ n: 5 }], truncated: false }], citations: [], warnings: ['Check the SQL.'], suggestions: [] }
  it('labels model answers and shows their SQL', async () => {
    serve((u) => (u.pathname === '/assistant/status' ? { body: { data: { language_model: true, provider: 'gemini', model: 'm', suggestions: ['Example question'] } } } : u.pathname === '/assistant/ask' ? { body: answer } : undefined))
    const user = open('/app/assistant')
    await user.click(await screen.findByRole('button', { name: 'Example question' }, { timeout: 15_000 }))
    expect(await screen.findByText('Mumbai had 5 orders.')).toBeInTheDocument()
    expect(screen.getByText(/Written by a language model/)).toBeInTheDocument()
    expect(screen.queryByText('Verified calculation')).not.toBeInTheDocument()
    expect(screen.getByLabelText('SQL query')).toHaveTextContent('select 5')
  }, 30_000)
})

it('report text is never treated as HTML', () => {
  const { container } = render(<Rich text={'<b>Bold</b> a &lt; b <img src=x onerror=alert(1)>'} />)
  expect(container.querySelector('img')).toBeNull()
  expect(container.querySelector('strong')).toHaveTextContent('Bold')
  expect(container).toHaveTextContent('a < b <img')
})
