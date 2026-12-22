import { useState } from 'react'
import { Bars, COLORS, Heatmap } from '@/components/charts'
import { ChartPanel, PageHeader, Panel, Stat } from '@/components/panel'
import { Await } from '@/components/states'
import { DataTable } from '@/components/table'
import { Segmented } from '@/components/ui/primitives'
import { inr, num, pct, signed } from '@/lib/format'
import { useAnalysis } from '@/lib/queries'

interface Summary {
  night_repeat: { night_customers: number; repeat_customers: number; repeat_rate_pct: number; avg_night_orders: number }
  segments: { segment: string; customers: number; share_of_customers_pct: number; night_orders: number; day_orders: number; gmv_per_customer: number }[]
  day_purchases_by_night_customers: { also_ordered_by_day_pct: number; also_ordered_by_day: number; day_orders_per_night_customer: number }
  lifetime: { customers_with_orders: number; avg_orders: number; median_orders: number; avg_net_gmv: number }
  lifetime_note: string
}
interface Retention { cohorts: { cohort_week: number; customers: number; retained_pct: number[] }[]; definition: string; caveat: string }
interface Frequency { distribution: { label: string; customers: number; share_pct: number }[]; denominator: string }
interface NewReturning { weeks: { study_week: number; orders_new: number; orders_returning: number; returning_order_share_pct: number }[]; definition: string; night_customers_before_launch: { ordered_before_launch_pct: number } }
interface Gap { difference: number; difference_ci: [number, number] }
interface Daytime {
  answer: string; selection_bias: string; raw: Gap & { day_orders_per_night_customer: number; day_orders_per_other_customer: number }; before_launch: Gap; matched: Gap
  difference_in_differences: { estimate: number; ci: [number, number] }; experiment: { effect_on_day_orders_per_user: number; effect_ci: [number, number]; note: string }
}
const SEGMENT: Record<string, string> = { day_only: 'Day only', day_and_night: 'Day and night', night_only: 'Night only', no_orders: 'No orders' }

function RetentionPanel() {
  const [scope, setScope] = useState<'night' | 'all'>('night')
  const q = useAnalysis<Retention>('/analytics/customers/retention', { scope })
  return (
    <Panel title="Cohort retention" hint={q.data?.definition} footer={q.data?.caveat} className="xl:col-span-2" action={<Segmented label="Orders counted" value={scope} onChange={setScope} options={[{ value: 'night', label: 'Night orders' }, { value: 'all', label: 'All orders' }]} />}>
      <Await query={q}>
        {(d) => {
          const width = Math.max(...d.cohorts.map((c) => c.retained_pct.length))
          // Week 0 is 100% by definition; leaving it out keeps the colours readable.
          return <Heatmap label="Share of each cohort ordering again, by weeks since the first order" unit="pct" digits={0} rows={d.cohorts.filter((c) => c.retained_pct.length > 1).map((c) => c.cohort_week)} columns={Array.from({ length: width - 1 }, (_, i) => i + 1)}
            values={d.cohorts.filter((c) => c.retained_pct.length > 1).map((c) => Array.from({ length: width - 1 }, (_, i) => c.retained_pct[i + 1] ?? null))} columnLabel={(c) => `+${c} wk`}
            rowLabel={(r) => `Week ${r} (${num(d.cohorts.find((c) => c.cohort_week === r)?.customers)})`} />
        }}
      </Await>
    </Panel>
  )
}

export default function Customers() {
  const summary = useAnalysis<Summary>('/analytics/customers/summary')
  const frequency = useAnalysis<Frequency>('/analytics/customers/frequency')
  const returning = useAnalysis<NewReturning>('/analytics/customers/new-vs-returning')
  const daytime = useAnalysis<Daytime>('/analytics/customers/daytime-comparison')
  return (
    <>
      <PageHeader title="Customer Intelligence">Who orders at night, and do they come back? All 42,000 customers, orders since launch. The dashboard filters do not apply here.</PageHeader>
      <Await query={summary} className="h-28">
        {(s) => (
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Stat label="Night repeat rate" value={pct(s.night_repeat.repeat_rate_pct, 2)} sub={`${num(s.night_repeat.repeat_customers)} of ${num(s.night_repeat.night_customers)} night customers`} />
            <Stat label="Night orders per night customer" value={num(s.night_repeat.avg_night_orders, 2)} sub="Since launch" />
            <Stat label="Night customers who also order by day" value={pct(s.day_purchases_by_night_customers.also_ordered_by_day_pct)} sub={`${num(s.day_purchases_by_night_customers.day_orders_per_night_customer, 2)} day orders each`} />
            <Stat label="Net GMV per customer, 16 weeks" value={inr(s.lifetime.avg_net_gmv)} sub={`${num(s.lifetime.median_orders)} orders (median)`} />
          </div>
        )}
      </Await>
      <div className="grid gap-5 xl:grid-cols-2">
        <ChartPanel title="Customer segments" name="segments" query={summary} hint="Share of all registered customers, by when they ordered since launch." rows={(s) => s.segments.map((x) => ({ ...x, segment: SEGMENT[x.segment] ?? x.segment }))}
          columns={[{ key: 'segment', label: 'Segment' }, { key: 'customers', label: 'Customers', unit: 'count' }, { key: 'share_of_customers_pct', label: 'Share', unit: 'pct' }, { key: 'night_orders', label: 'Night orders', unit: 'count' }, { key: 'day_orders', label: 'Day orders', unit: 'count' }, { key: 'gmv_per_customer', label: 'GMV per customer', unit: 'inr' }]}
          chart={(rows) => <Bars data={rows as never} x="segment" horizontal showValues series={[{ key: 'customers', name: 'Customers', color: COLORS.night }]} label="Customers by segment" />} />
        <ChartPanel title="Night orders per night customer" name="frequency" query={frequency} footer={frequency.data?.denominator} rows={(f) => f.distribution}
          columns={[{ key: 'label', label: 'Night orders' }, { key: 'customers', label: 'Customers', unit: 'count' }, { key: 'share_pct', label: 'Share', unit: 'pct' }]}
          chart={(rows) => <Bars data={rows as never} x="label" series={[{ key: 'customers', name: 'Customers', color: COLORS.night }]} label="Customers by number of night orders" />} />
        <RetentionPanel />
        <ChartPanel title="New and returning night customers" name="new_vs_returning" query={returning} hint={returning.data?.definition} rows={(d) => d.weeks}
          footer={returning.data && `${pct(returning.data.night_customers_before_launch.ordered_before_launch_pct)} of night customers had already ordered by day before launch.`}
          columns={[{ key: 'study_week', label: 'Week' }, { key: 'orders_new', label: 'New customers', unit: 'count' }, { key: 'orders_returning', label: 'Returning customers', unit: 'count' }, { key: 'returning_order_share_pct', label: 'Returning share', unit: 'pct' }]}
          chart={(rows) => <Bars data={rows as never} x="study_week" stacked xFormat={(w) => `Week ${w}`} series={[{ key: 'orders_returning', name: 'Returning', color: COLORS.night }, { key: 'orders_new', name: 'New', color: COLORS.day }]} label="Night orders from new and returning customers by week" />} />
        <Panel title="Do night customers order more by day?" footer={daytime.data?.selection_bias}>
          <Await query={daytime}>
            {(d) => {
              const rows = [
                { what: `Night customers (${num(d.raw.day_orders_per_night_customer, 2)}) against all others (${num(d.raw.day_orders_per_other_customer, 2)})`, v: d.raw.difference, ci: d.raw.difference_ci },
                { what: 'Same groups before launch', v: d.before_launch.difference, ci: d.before_launch.difference_ci }, { what: 'Change since before launch', v: d.difference_in_differences.estimate, ci: d.difference_in_differences.ci },
                { what: 'Matched on city and earlier orders', v: d.matched.difference, ci: d.matched.difference_ci }, { what: 'Randomised offer against control', v: d.experiment.effect_on_day_orders_per_user, ci: d.experiment.effect_ci },
              ]
              return <>
                <p className="mb-3 text-sm font-medium">{d.answer}</p>
                <DataTable caption="Day orders of night customers" rows={rows} columns={[{ key: 'what', label: 'Comparison' }, { key: 'v', label: 'Day orders per customer', align: 'right', render: (r) => signed(r.v, 3, '') }, { key: 'ci', label: '95% interval', align: 'right', render: (r) => `${num(r.ci[0], 3)} to ${num(r.ci[1], 3)}` }]} />
              </>
            }}
          </Await>
        </Panel>
      </div>
      {summary.data && <p className="text-xs text-muted">{summary.data.lifetime_note}</p>}
    </>
  )
}
