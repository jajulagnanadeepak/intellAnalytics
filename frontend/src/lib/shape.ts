import type { Step } from '@/components/charts'
import type { Row } from './types'

/** Rows of (x, series) turned into one object per x, ready for a multi-series chart. */
export function pivot(rows: Row[], x: keyof Row, series: keyof Row, metric: keyof Row): Record<string, unknown>[] {
  const out = new Map<unknown, Record<string, unknown>>()
  for (const r of rows) {
    const d = out.get(r[x]) ?? { [x]: r[x] }
    d[String(r[series])] = r[metric]
    out.set(r[x], d)
  }
  return [...out.values()].sort((a, b) => (typeof a[x] === 'number' ? (a[x] as number) - (b[x] as number) : String(a[x]).localeCompare(String(b[x]))))
}

/** GMV down to contribution margin. The steps add up to the margin the API reports. */
export function marginSteps(r: Row, perOrder: boolean): Step[] {
  const n = perOrder ? r.orders || 1 : 1
  const net = r.net_revenue ?? 0
  const goods = r.gmv - r.discounts - (net - r.delivery_fees)
  const steps: Step[] = [
    { label: 'GMV', value: r.gmv, kind: 'total' },
    { label: 'Discounts', value: -r.discounts, kind: 'step' },
    { label: 'Cost of goods', value: -goods, kind: 'step' },
    { label: 'Delivery fees', value: r.delivery_fees, kind: 'step' },
    { label: 'Net revenue', value: net, kind: 'total' },
    { label: 'Rider cost', value: -(r.rider_cost ?? 0), kind: 'step' },
    { label: 'Packaging', value: -(r.packaging_cost ?? 0), kind: 'step' },
    { label: 'Night store cost', value: -(r.store_cost ?? 0), kind: 'step' },
    { label: 'Contribution margin', value: r.contribution_margin ?? 0, kind: 'total' },
  ]
  return steps.map((s) => ({ ...s, value: s.value / n }))
}
