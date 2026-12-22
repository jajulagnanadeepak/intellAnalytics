import { full, inr, signed, type Unit } from '@/lib/format'
import { useBreakdown } from '@/lib/queries'
import type { Breakdown, Row } from '@/lib/types'
import { ChartPanel } from './panel'
import { useMetrics } from './performance'
import { DataTable } from './table'

interface Line { metric: string; unit: Unit; night: number | null; day: number | null }
/** Night and day side by side. Ignores the period filter, which would empty one column. */
export function NightDayTable({ className }: { className?: string }) {
  const metrics = useMetrics()
  const query = useBreakdown(['period'], { period: null })
  const rows = (d: Breakdown): Line[] => {
    const get = (p: string, k: keyof Row) => (d.rows.find((r) => r.period === p)?.[k] ?? null) as number | null
    return metrics.map((m) => ({ metric: m.label, unit: m.unit, night: get('night', m.key), day: get('day', m.key) }))
  }
  const gap = (l: Line) => {
    if (l.night === null || l.day === null) return '–'
    if (l.unit === 'pct') return signed(l.night - l.day, 1, ' pts')
    return l.night >= 0 && l.day > 0 ? signed(100 * (l.night / l.day - 1)) : inr(l.night - l.day, 2)
  }
  const table = (r: Line[]) => (
    <DataTable caption="Night against day" rows={r} columns={[
      { key: 'metric', label: 'Metric' }, { key: 'night', label: 'Night', align: 'right', render: (l) => full(l.night, l.unit) }, { key: 'day', label: 'Day', align: 'right', render: (l) => full(l.day, l.unit) },
      { key: 'gap', label: 'Night vs day', align: 'right', render: gap },
    ]} />
  )
  return (
    <ChartPanel title="Night against day" name="night_vs_day" className={className} query={query} rows={rows} chart={table} footer="The delivery promise is 15 minutes at night and 10 by day, so the on-time rates use different targets."
      columns={[{ key: 'metric', label: 'Metric' }, { key: 'night', label: 'Night', align: 'right' }, { key: 'day', label: 'Day', align: 'right' }]} />
  )
}
