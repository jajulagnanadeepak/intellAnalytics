import { PageHeader, Panel } from '@/components/panel'
import { HourPanel, MarginHeatmap, PlacePanel, TrendPanel, useMetrics } from '@/components/performance'
import { Await } from '@/components/states'
import { CsvButton, DataTable } from '@/components/table'
import { Badge, Button } from '@/components/ui/primitives'
import { useDrill } from '@/lib/drill'
import { full, inr, num } from '@/lib/format'
import { useAnalysis, useBreakdown } from '@/lib/queries'
import { useAccess } from '@/lib/session'
import type { FeeOption, Row } from '@/lib/types'
import { useFilters } from '@/stores/filters'

interface Worst { worst_city: string; worst_margin_per_order: number; runner_up: string; runner_up_margin_per_order: number; gap_ci: [number, number]; probability_worst_pct: number }

function FeeOptions() {
  const q = useAnalysis<FeeOption[]>('/analytics/scenarios/fee-options')
  const worst = useAnalysis<Worst>('/analytics/unit-economics/worst-city')
  const w = worst.data
  return (
    <Panel title="Should night delivery stay in each city?" footer="Modelled over the eight weeks since launch. Ranges use the order lift of all eight weeks and of the last four. These figures do not follow the filters.">
      {w && <p className="mb-3 text-sm">{w.worst_city} has the lowest margin per night order ({inr(w.worst_margin_per_order, 2)}). {w.gap_ci[0] <= 0
        ? `${w.runner_up} (${inr(w.runner_up_margin_per_order, 2)}) is too close to call: ${w.worst_city} is worst in ${num(w.probability_worst_pct)}% of resamples.` : `The gap to ${w.runner_up} is clear.`}</p>}
      <Await query={q}>
        {(rows) => (
          <DataTable caption="Margin with and without the delivery fee" rows={rows} columns={[
            { key: 'city', label: 'City' }, { key: 'orders_per_store_night', label: 'Orders per store-night', align: 'right', render: (r) => num(r.orders_per_store_night, 1) }, { key: 'observed_mixed_fee', label: 'Observed margin', align: 'right', render: (r) => inr(r.observed_mixed_fee) },
            { key: 'everyone_pays_25', label: 'If everyone pays 25', align: 'right', render: (r) => `${inr(r.everyone_pays_25)} to ${inr(r.everyone_pays_25_late_lift)}` },
            { key: 'free_for_everyone', label: 'If free for everyone', align: 'right', render: (r) => `${inr(r.free_for_everyone_late_lift)} to ${inr(r.free_for_everyone)}` },
            { key: 'verdict_with_fee', label: 'With the fee', render: (r) => <Badge tone={{ positive: 'good', borderline: 'warn', negative: 'bad' }[r.verdict_with_fee] as 'good'}>{{ positive: 'earns money', borderline: 'borderline', negative: 'loses money' }[r.verdict_with_fee]}</Badge> },
          ]} />
        )}
      </Await>
    </Panel>
  )
}

export default function Cities() {
  const finance = useAccess()('finance')
  const metrics = useMetrics()
  const city = useFilters((s) => s.city)
  const set = useFilters((s) => s.set)
  const drill = useDrill()
  const by = city.length === 1 ? 'store' : 'city'
  const q = useBreakdown([by])
  return (
    <>
      <PageHeader title="City Performance" action={city.length === 1 && <Button onClick={() => set({ city: [] })}>Back to all cities</Button>}>
        {by === 'city' ? 'Compare cities, then select one to see its seven stores.' : `Stores in ${city[0]}. Four of them are open at night.`}
      </PageHeader>
      <Panel title={by === 'city' ? 'Cities' : `Stores in ${city[0]}`} action={q.data && <CsvButton name={by} columns={[by, ...metrics.map((m) => m.key as string)]} rows={q.data.rows} />}>
        <Await query={q} empty={(d) => !d.rows.length}>
          {(d) => <DataTable<Row> caption={`Metrics by ${by}`} rows={d.rows} onRow={(r) => (by === 'city' ? drill.city(r.city!) : drill.store(r.store!))} rowLabel={(r) => `Show ${r[by]}`}
            columns={[{ key: by, label: by === 'city' ? 'City' : 'Store' }, ...metrics.map((m) => ({ key: m.key as string, label: m.label, align: 'right' as const, render: (r: Row) => <span className={m.unit === 'inr' && Number(r[m.key]) < 0 ? 'text-bad' : ''}>{full(r[m.key] as number, m.unit)}</span> }))]} />}
        </Await>
      </Panel>
      <div className="grid gap-5 xl:grid-cols-2">
        <PlacePanel initial={finance ? 'margin_per_order' : 'gmv'} />
        <TrendPanel initial="orders" />
        {finance && <MarginHeatmap />}
        <HourPanel />
      </div>
      {finance && <FeeOptions />}
    </>
  )
}
