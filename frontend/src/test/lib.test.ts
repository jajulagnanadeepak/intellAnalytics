import { afterEach, describe, expect, it, vi } from 'vitest'
import { cellColor, niceCeil, waterfallBars } from '@/components/charts'
import { ApiError, get, query, toCsv } from '@/lib/api'
import { compact, day, full, inr, moment, num, signed, tick } from '@/lib/format'
import { marginSteps, pivot } from '@/lib/shape'
import type { Effect, Row } from '@/lib/types'
import { verdict, weekTone } from '@/pages/experiment'
import { activeCount, DEFAULTS, fromPayload, toParams, useFilters } from '@/stores/filters'

afterEach(() => vi.unstubAllGlobals())

describe('formatting', () => {
  it('writes money, counts and gaps', () => {
    expect([inr(-631513.43), inr(97.174, 2), inr(-0.001), inr(null), num(-0.0001, 2)]).toEqual(['-₹631,513', '₹97.17', '₹0', '–', '0.00'])
    expect([compact(97_003_805, 'inr'), compact(173_726), compact(9999), compact(68.9, 'pct'), compact(NaN)]).toEqual(['₹97.00M', '173.7K', '9,999', '68.9%', '–'])
    expect([tick(16500), tick(0.02, 'orders'), tick(-600000, 'inr'), tick(0, 'inr')]).toEqual(['16.5K', '0.02', '-₹600K', '₹0'])
    expect([signed(14.855), signed(-0.02), signed(undefined), full(0.746706, 'orders')]).toEqual(['+14.9%', '0.0%', '–', '0.7467'])
  })
  it('keeps calendar dates and shows moments in Indian time', () => {
    expect(day('2026-09-28', true)).toMatch(/^28 Sept? 2026$/)
    expect(moment('2026-12-21T19:40:07Z')).toContain('22 Dec 2026, 01:10 IST')
  })
})

describe('api client', () => {
  it('builds repeated parameters and drops empty ones', () => expect(query({ city: ['Mumbai', 'Pune & Co'], week: [], period: null, hour_from: 0 })).toBe('?city=Mumbai&city=Pune+%26+Co&hour_from=0'))
  it('reports server messages, validation errors and network failures', async () => {
    const reply = (status: number, body: unknown) => vi.stubGlobal('fetch', async () => new Response(JSON.stringify(body), { status }))
    reply(404, { error: { code: 'not_found', message: 'Unknown city: Pune' } })
    await expect(get('/x')).rejects.toMatchObject({ status: 404, message: 'Unknown city: Pune' })
    reply(422, { detail: [{ loc: ['query', 'hour_from'], msg: 'too large' }] })
    await expect(get('/x')).rejects.toThrow('hour_from: too large')
    vi.stubGlobal('fetch', async () => { throw new TypeError('offline') })
    await expect(get('/x')).rejects.toBeInstanceOf(ApiError)
    vi.stubGlobal('fetch', async () => new Response('<html>Bad gateway</html>', { status: 502 }))
    await expect(get('/x')).rejects.toThrow('status 502')
  })
  it('announces a lost session', async () => {
    const heard = vi.fn()
    window.addEventListener('zippto:signed-out', heard)
    vi.stubGlobal('fetch', async () => new Response('{}', { status: 401 }))
    await expect(get('/dashboard/kpis')).rejects.toThrow()
    await expect(get('/auth/me')).rejects.toThrow()
    expect(heard).toHaveBeenCalledTimes(1)
    window.removeEventListener('zippto:signed-out', heard)
  })
  it('writes safe CSV', () => expect(toCsv(['a', 'b'], [{ a: '=1+1', b: -5 }, { a: 'x, "y"', b: null }])).toBe('\uFEFFa,b\r\n\'=1+1,-5\r\n"x, ""y""",'))
})

describe('filters', () => {
  const o = { launch_date: '2026-09-28' }
  it('turns the date presets into parameters', () => {
    expect(toParams(DEFAULTS, o)).toMatchObject({ date_from: '2026-09-28', date_to: null })
    expect(toParams({ ...DEFAULTS, range: 'all', date_from: '2026-01-01' }, o)).toMatchObject({ date_from: null })
    expect(toParams({ ...DEFAULTS, range: 'custom', date_from: '2026-10-01', date_to: '2026-10-05' }, o)).toMatchObject({ date_from: '2026-10-01', date_to: '2026-10-05' })
  })
  it('restores saved views', () => {
    expect(fromPayload({ date_from: '2026-09-28', city: ['Mumbai'], junk: 1 }, o)).toEqual({ ...DEFAULTS, city: ['Mumbai'] })
    expect(fromPayload({}, o).range).toBe('all')
    expect(fromPayload({ date_from: '2026-10-01' }, o)).toMatchObject({ range: 'custom', date_from: '2026-10-01' })
  })
  it('clears stores with the city, counts active filters and resets', () => {
    const s = useFilters.getState()
    s.set({ city: ['Mumbai'], store: ['SMUM00'] })
    expect(useFilters.getState().store).toEqual(['SMUM00'])
    s.set({ city: ['Bengaluru'] })
    expect(useFilters.getState().store).toEqual([])
    s.set({ hour_from: 0 })
    expect(activeCount(useFilters.getState())).toBe(2)
    s.reset()
    expect(activeCount(useFilters.getState())).toBe(0)
  })
})

describe('chart data', () => {
  const row = { orders: 10, gmv: 5000, discounts: 100, delivery_fees: 250, net_revenue: 0.22 * 4900 + 250, rider_cost: 580, packaging_cost: 70, store_cost: 2300 } as Row
  row.contribution_margin = row.net_revenue! - 580 - 70 - 2300
  it('waterfall steps end at the reported margin', () => {
    const bars = waterfallBars(marginSteps(row, false))
    expect(bars.at(-2)!.end).toBeCloseTo(row.contribution_margin!)
    expect(bars.find((b) => b.label === 'Cost of goods')!.value).toBeCloseTo(-0.78 * 4900)
    expect(bars.find((b) => b.label === 'Net revenue')!.value).toBeCloseTo(bars.find((b) => b.label === 'Delivery fees')!.end)
    expect(marginSteps(row, true).at(-1)!.value).toBeCloseTo(row.contribution_margin! / 10)
  })
  it('pivots and sorts by number', () => {
    const rows = [{ week: 10, period: 'night', orders: 1 }, { week: 9, period: 'day', orders: 2 }, { week: 9, period: 'night', orders: 3 }] as Row[]
    expect(pivot(rows, 'week', 'period', 'orders')).toEqual([{ week: 9, day: 2, night: 3 }, { week: 10, night: 1 }])
  })
  it('rounds axis ends up', () => expect([896_282, 1000, 52.1, 0.03].map(niceCeil)).toEqual([1_000_000, 1000, 60, 0.03]))
  it('colours losses and gains differently', () => {
    expect(cellColor(-60, -60, 3, true)).toContain('--neg) 62%')
    expect(cellColor(3, -60, 3, true)).toContain('--pos) 3%')
    expect(cellColor(null, 0, 1, false)).toBe('transparent')
  })
})

describe('experiment wording', () => {
  const e = (significant: boolean, difference: number) => ({ significant, difference }) as Effect
  it('never presents an inconclusive result as a win', () => {
    expect(verdict(e(false, 5))).toEqual({ label: 'Inconclusive', tone: 'neutral', interval: 'none' })
    expect(verdict(e(true, 5)).tone).toBe('good')
    expect(verdict(e(true, -5)).tone).toBe('bad')
    expect(weekTone({ p_value: 0.062, lift_ci_pct: [0.003, 15.6] })).toBe('none')
    expect(weekTone({ p_value: 0.001, lift_ci_pct: [4, 20] })).toBe('good')
  })
})
