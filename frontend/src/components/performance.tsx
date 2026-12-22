import { useState } from 'react'
import { Link } from 'react-router-dom'
import { day, full, GROUP_LABEL, hourLabel, type Unit } from '@/lib/format'
import { useDrill } from '@/lib/drill'
import { useBreakdown, useHeatmap } from '@/lib/queries'
import { useAccess } from '@/lib/session'
import { pivot } from '@/lib/shape'
import type { Breakdown, Row } from '@/lib/types'
import { useFilters } from '@/stores/filters'
import { Bars, COLORS, Heatmap, Lines, type Series } from './charts'
import { ChartPanel, Panel } from './panel'
import { Await } from './states'
import { type Column, DataTable } from './table'
import { Segmented, Select } from './ui/primitives'

export interface MetricOption { key: keyof Row; label: string; unit: Unit; finance?: boolean; additive?: boolean }
export const METRICS: MetricOption[] = [
  { key: 'orders', label: 'Orders', unit: 'count', additive: true },
  { key: 'gmv', label: 'GMV', unit: 'inr', additive: true },
  { key: 'contribution_margin', label: 'Contribution margin', unit: 'inr', finance: true },
  { key: 'margin_per_order', label: 'Margin per order', unit: 'inr', finance: true },
  { key: 'aov', label: 'Average order value', unit: 'inr' },
  { key: 'on_time_pct', label: 'On-time delivery', unit: 'pct' },
  { key: 'refund_rate', label: 'Refund rate', unit: 'pct' },
  { key: 'avg_delivery_minutes', label: 'Delivery time', unit: 'minutes' },
]
export const useMetrics = () => {
  const can = useAccess()
  return METRICS.filter((m) => !m.finance || can('finance'))
}
export const PERIODS: Series[] = [{ key: 'night', name: 'Night', color: COLORS.night }, { key: 'day', name: 'Day', color: COLORS.day }]

const MetricSelect = ({ value, onChange }: { value: MetricOption; onChange: (m: MetricOption) => void }) => {
  const metrics = useMetrics()
  return <Select aria-label="Metric" className="h-8 w-auto text-xs" value={value.key} onChange={(e) => onChange(metrics.find((m) => m.key === e.target.value)!)}>{metrics.map((m) => <option key={m.key} value={m.key}>{m.label}</option>)}</Select>
}
const metric = (key: keyof Row) => METRICS.find((m) => m.key === key)!

/** Weekly trend; one selected week shows its days. */
export function TrendPanel({ initial, title, className }: { initial: keyof Row; title?: string; className?: string }) {
  const [m, setMetric] = useState(metric(initial))
  const week = useFilters((s) => s.week)
  const drill = useDrill()
  const grain = week.length === 1 ? 'day' : 'week'
  const query = useBreakdown([grain, 'period'])
  const format = (v: string | number) => (grain === 'day' ? day(String(v)) : `Week ${v}`)
  const series = PERIODS.filter((p) => query.data?.rows.some((r) => r.period === p.key))
  const shared = { x: grain, series, unit: m.unit, xFormat: format, label: `${m.label} by ${grain}, night and day`, onSelect: grain === 'week' ? (d: Record<string, unknown>) => drill.week(Number(d.week)) : undefined }
  const columns: Column<Record<string, unknown>>[] = [{ key: grain, label: grain === 'day' ? 'Day' : 'Week', render: (r) => format(r[grain] as string) }, ...series.map((s) => ({ key: s.key, label: s.name, unit: m.unit }))]
  return (
    <ChartPanel title={title ?? 'Trend'} name={`trend_${m.key}`} className={className} query={query} columns={columns} action={<MetricSelect value={m} onChange={setMetric} />}
      hint={grain === 'week' ? 'Select a week to see its days.' : 'Days of the selected week. Clear the week filter to go back.'} rows={(d) => pivot(d.rows, grain, 'period', m.key)}
      onRow={grain === 'week' ? (r) => drill.week(Number(r.week)) : undefined} rowLabel={(r) => `Show days of week ${String(r.week)}`}
      chart={(rows) => m.additive ? <Bars {...shared} data={rows} stacked /> : <Lines {...shared} data={rows} />} />
  )
}

/** Cities ranked by a metric; one selected city shows its stores. */
export function PlacePanel({ initial, className }: { initial: keyof Row; className?: string }) {
  const [m, setMetric] = useState(metric(initial))
  const city = useFilters((s) => s.city)
  const drill = useDrill()
  const by = city.length === 1 ? 'store' : 'city'
  const query = useBreakdown([by])
  const go = (d: object) => (by === 'city' ? drill.city(String((d as Row).city)) : drill.store(String((d as Row).store)))
  return (
    <ChartPanel title={by === 'city' ? 'City ranking' : `Stores in ${city[0]}`} name={`${by}_${m.key}`} className={className} query={query} action={<MetricSelect value={m} onChange={setMetric} />}
      hint={by === 'city' ? 'Select a city to see its stores.' : 'Clear the city filter to go back to all cities.'}
      columns={[{ key: by, label: by === 'city' ? 'City' : 'Store' }, { key: m.key, label: m.label, unit: m.unit }, ...(m.key === 'orders' ? [] : [{ key: 'orders', label: 'Orders', unit: 'count' as const }])]}
      rows={(d: Breakdown) => [...d.rows].sort((a, b) => Number(b[m.key] ?? -Infinity) - Number(a[m.key] ?? -Infinity))} onRow={go} rowLabel={(r) => `Show ${String(r[by])}`}
      chart={(rows) => <Bars data={rows as never} x={by} series={[{ key: m.key, name: m.label, color: COLORS.pos }]} unit={m.unit} label={`${m.label} by ${by}`} horizontal showValues signColors={m.unit === 'inr'} onSelect={go} />} />
  )
}

export function HourPanel({ initial = 'orders', className }: { initial?: keyof Row; className?: string }) {
  const [m, setMetric] = useState(metric(initial))
  const drill = useDrill()
  const query = useBreakdown(['hour', 'period'])
  const signed = m.unit === 'inr' && m.finance
  return (
    <ChartPanel<Breakdown, Row> title="Hour of day" name={`hour_${m.key}`} className={className} query={query} action={<MetricSelect value={m} onChange={setMetric} />} hint="Select an hour to see its orders. Times are IST."
      columns={[{ key: 'hour', label: 'Hour', render: (r) => hourLabel(Number(r.hour)) }, { key: 'period', label: 'Period' }, { key: m.key, label: m.label, unit: m.unit }]} rows={(d) => d.rows}
      onRow={(r) => drill.hour(Number(r.hour))} rowLabel={(r) => `Show orders at ${hourLabel(Number(r.hour))}`}
      chart={(rows) => signed
        ? <Bars data={rows as never} x="hour" series={[{ key: m.key, name: m.label, color: COLORS.pos }]} signColors unit={m.unit} xFormat={(h) => hourLabel(Number(h))} label={`${m.label} by hour`} onSelect={(d) => drill.hour(Number(d.hour))} />
        : <Bars data={pivot(rows, 'hour', 'period', m.key)} x="hour" stacked series={PERIODS} unit={m.unit} xFormat={(h) => hourLabel(Number(h))} label={`${m.label} by hour`} onSelect={(d) => drill.hour(Number(d.hour))} />} />
  )
}

export function MarginHeatmap({ title = 'Night margin per order', className }: { title?: string; className?: string }) {
  const [columns, setColumns] = useState<'week' | 'hour'>('week')
  const city = useFilters((s) => s.city)
  const drill = useDrill()
  const rows = city.length === 1 ? 'store' : 'city'
  const query = useHeatmap(rows, columns, 'margin_per_order', { period: 'night' })
  return (
    <Panel title={title} className={className} hint="Contribution margin per night order in INR, after store cost. Blue earns money, red loses money. Always shows night orders."
      action={<Segmented label="Columns" value={columns} onChange={setColumns} options={[{ value: 'week', label: 'Week' }, { value: 'hour', label: 'Hour' }]} />}>
      <Await query={query} empty={(d) => !d.rows.length}>
        {(d) => <Heatmap rows={d.rows} columns={d.columns} values={d.values} unit="inr" digits={1} diverging label={`${title} by ${rows} and ${columns}`} columnLabel={(c) => (columns === 'week' ? `W${c}` : hourLabel(Number(c)))}
          onRow={(r) => (rows === 'city' ? drill.city(String(r)) : drill.store(String(r)))} onColumn={(c) => (columns === 'week' ? drill.week(Number(c)) : drill.hour(Number(c)))}
          title={(i, j) => `${d.orders[i]?.[j] ?? 0} orders`} />}
      </Await>
    </Panel>
  )
}

export function GroupPanel({ className }: { className?: string }) {
  const metrics = useMetrics().filter((m) => m.key !== 'contribution_margin')
  const query = useBreakdown(['group'], { period: 'night' })
  return (
    <Panel title="Free delivery against control, night orders" className={className}
      footer={<>Totals of the two groups, not a test result. For effects with uncertainty see the <Link to="/app/experiment" className="text-brand underline">Experimentation Studio</Link>.</>}>
      <Await query={query} empty={(d) => !d.rows.length}>
        {(d) => <DataTable caption="Experiment groups" rows={metrics} columns={[{ key: 'label', label: 'Metric' }, ...['free_delivery', 'control'].map((g) => ({
          key: g, label: GROUP_LABEL[g]!, align: 'right' as const, render: (m: MetricOption) => <>{full(d.rows.find((r) => r.group === g)?.[m.key] as number | undefined, m.unit)}</>,
        }))]} />}
      </Await>
    </Panel>
  )
}
