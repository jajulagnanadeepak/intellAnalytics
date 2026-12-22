import { AlertTriangle } from 'lucide-react'
import { useState } from 'react'
import { BreakEven } from '@/components/break-even'
import { Bars, COLORS, Waterfall } from '@/components/charts'
import { ChartPanel, PageHeader, Panel, Stat } from '@/components/panel'
import { HourPanel, MarginHeatmap, PERIODS, PlacePanel, TrendPanel } from '@/components/performance'
import { Await } from '@/components/states'
import { CsvButton, DataTable } from '@/components/table'
import { Segmented } from '@/components/ui/primitives'
import { hourLabel, inr, num, pct } from '@/lib/format'
import { useBreakdown } from '@/lib/queries'
import { marginSteps } from '@/lib/shape'
import type { Row } from '@/lib/types'

function LossWarnings() {
  const cities = useBreakdown(['city'], { period: 'night' })
  const hours = useBreakdown(['hour'], {})
  const bad = (cities.data?.rows ?? []).filter((r) => (r.contribution_margin ?? 0) < 0).sort((a, b) => (a.margin_per_order ?? 0) - (b.margin_per_order ?? 0))
  const badHours = (hours.data?.rows ?? []).filter((r) => (r.contribution_margin ?? 0) < 0)
  if (!bad.length && !badHours.length) return null
  return (
    <div role="status" className="flex gap-3 rounded-xl border border-warn/40 bg-warn/10 p-4 text-sm">
      <AlertTriangle className="mt-0.5 size-4 shrink-0 text-warn" aria-hidden />
      <div className="space-y-1">
        <p className="font-medium">Loss-making in this selection</p>
        {bad.length > 0 && <p>Night orders in {bad.map((r) => `${r.city} (${inr(r.margin_per_order, 2)} per order)`).join(', ')}.</p>}
        {badHours.length > 0 && <p>Hours starting at {badHours.map((r) => hourLabel(r.hour!)).join(', ')}, with their share of night store cost.</p>}
      </div>
    </div>
  )
}

const EXPLAIN: { label: string; how: string; value: (r: Row) => number | undefined }[] = [
  { label: 'GMV', how: 'Basket value of delivered orders', value: (r) => r.gmv },
  { label: 'Discounts', how: 'Promo discounts given', value: (r) => -r.discounts },
  { label: 'Goods margin', how: '22% x (GMV - discounts)', value: (r) => (r.net_revenue ?? 0) - r.delivery_fees },
  { label: 'Delivery fees', how: 'Fees paid: 15 by day, 25 or 0 at night', value: (r) => r.delivery_fees },
  { label: 'Net revenue', how: 'Goods margin + delivery fees', value: (r) => r.net_revenue },
  { label: 'Rider cost', how: '58, 42 or 34 per order, by hour', value: (r) => -(r.rider_cost ?? 0) },
  { label: 'Packaging', how: '7 x orders', value: (r) => -(r.packaging_cost ?? 0) },
  { label: 'Night store cost', how: '2,300 x store-nights', value: (r) => -(r.store_cost ?? 0) },
  { label: 'Contribution margin', how: 'Net revenue - rider - packaging - store', value: (r) => r.contribution_margin },
]

export default function UnitEconomics() {
  const [basis, setBasis] = useState<'order' | 'total'>('order')
  const periods = useBreakdown(['period'])
  return (
    <>
      <PageHeader title="Unit Economics">What is left of each order after goods, riders, packaging and night stores. Zippto keeps 22% of goods value plus the delivery fee.</PageHeader>
      <LossWarnings />
      <Await query={periods} className="h-96" empty={(d) => !d.rows.length}>
        {(d) => {
          const night = d.rows.find((r) => r.period === 'night')
          return (
            <div className="space-y-5">
              <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
                {d.rows.map((r) => <Stat key={r.period} label={`Margin per ${r.period} order`} value={inr(r.margin_per_order, 2)} tone={(r.margin_per_order ?? 0) < 0 ? 'bad' : 'good'} sub={`${inr(r.contribution_margin)} in total`} />)}
                {night && <Stat label="Store-nights" value={d.cost_basis.key === 'full' ? num(night.store_nights) : 'Partial'} sub={d.cost_basis.key === 'full' ? `${num(night.zero_order_store_nights)} without orders, still charged` : 'The filters cut through nights'} />}
                {night && <Stat label="Night store cost per order" value={inr((night.store_cost ?? 0) / (night.orders || 1), 2)} sub={d.cost_basis.key === 'full' && night.store_nights ? `${num(night.orders / night.store_nights, 1)} orders per store and night` : undefined} />}
              </div>
              <div className="grid gap-5 2xl:grid-cols-2">
                {[...d.rows].sort((a) => (a.period === 'night' ? -1 : 1)).map((r) => (
                  <Panel key={r.period} title={`From GMV to margin, ${r.period} orders`} footer={r.period === 'night' ? d.cost_basis.note : 'Day orders carry no night store cost.'} hint="Grey bars are totals, blue adds and red subtracts."
                    action={<Segmented label="Basis" value={basis} onChange={setBasis} options={[{ value: 'order', label: 'Per order' }, { value: 'total', label: 'Total' }]} />}>
                    <Waterfall steps={marginSteps(r, basis === 'order')} label={`Waterfall from GMV to contribution margin for ${r.period} orders`} />
                  </Panel>
                ))}
              </div>
              <Panel title="Cost components and how they are calculated" action={<CsvButton name="unit_economics" columns={['component', 'calculation', ...d.rows.map((r) => r.period!)]} rows={EXPLAIN.map((e) => ({ component: e.label, calculation: e.how, ...Object.fromEntries(d.rows.map((r) => [r.period, e.value(r)])) }))} />}>
                <DataTable caption="Cost components" rows={EXPLAIN} columns={[
                  { key: 'label', label: 'Component' }, { key: 'how', label: 'Calculation (INR)' },
                  ...d.rows.flatMap((r) => [
                    { key: `${r.period}-t`, label: `${r.period === 'night' ? 'Night' : 'Day'} total`, align: 'right' as const, render: (e: (typeof EXPLAIN)[number]) => inr(e.value(r)) },
                    { key: `${r.period}-o`, label: 'per order', align: 'right' as const, render: (e: (typeof EXPLAIN)[number]) => inr((e.value(r) ?? 0) / (r.orders || 1), 2) },
                  ]),
                ]} />
              </Panel>
            </div>
          )
        }}
      </Await>
      <div className="grid gap-5 xl:grid-cols-2">
        <ChartPanel title="Cost per order" name="cost_per_order" query={periods} hint="Rider, packaging and night store cost of one order."
          rows={(d) => (['rider_cost', 'packaging_cost', 'store_cost'] as const).map((k) => ({ cost: { rider_cost: 'Rider', packaging_cost: 'Packaging', store_cost: 'Night store' }[k], ...Object.fromEntries(d.rows.map((r) => [r.period, (r[k] ?? 0) / (r.orders || 1)])) }) as Record<string, unknown>)}
          columns={[{ key: 'cost', label: 'Cost' }, { key: 'night', label: 'Night', unit: 'inr' }, { key: 'day', label: 'Day', unit: 'inr' }]}
          chart={(rows, d) => <Bars data={rows} x="cost" unit="inr" showValues series={PERIODS.filter((p) => d.rows.some((r) => r.period === p.key))} label="Cost per order by component" />} />
        <HourPanel initial="margin_per_order" />
        <PlacePanel initial="margin_per_order" />
        <MarginHeatmap />
        <StoreNights />
        <TrendPanel initial="margin_per_order" title="Margin over time" />
      </div>
      <BreakEven />
    </>
  )
}

function StoreNights() {
  const q = useBreakdown(['store'], { period: 'night', hour_from: null, hour_to: null, group: null, cohort: null })
  return (
    <ChartPanel title="Orders per store and night" name="store_nights" query={q} hint="Each night store costs INR 2,300 a night, with or without orders. Hour, group and cohort filters do not apply here."
      rows={(d) => d.rows.filter((r) => r.store_nights > 0).map((r) => ({ store: r.store, per_night: r.orders / r.store_nights, store_nights: r.store_nights, empty: r.zero_order_store_nights, share: (100 * (r.contribution_margin ?? 0)) / (r.gmv || 1) }))}
      columns={[{ key: 'store', label: 'Store' }, { key: 'per_night', label: 'Orders per night', align: 'right', render: (r) => num(r.per_night, 1) }, { key: 'store_nights', label: 'Store-nights', unit: 'count' },
        { key: 'empty', label: 'Without orders', unit: 'count' }, { key: 'share', label: 'Margin, % of GMV', align: 'right', render: (r) => pct(r.share) }]}
      footer={q.data && `${num(q.data.rows.reduce((s, r) => s + r.zero_order_store_nights, 0))} of ${num(q.data.rows.reduce((s, r) => s + r.store_nights, 0))} store-nights had no orders.`}
      chart={(rows) => <Bars data={rows as never} x="store" series={[{ key: 'per_night', name: 'Orders per night', color: COLORS.night }]} label="Average night orders per store" />} />
  )
}
