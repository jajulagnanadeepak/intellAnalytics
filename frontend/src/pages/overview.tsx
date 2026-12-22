import { ForecastSummary } from '@/components/forecast-summary'
import { InsightsPanel } from '@/components/insights'
import { KpiGrid } from '@/components/kpi'
import { PageHeader } from '@/components/panel'
import { GroupPanel, HourPanel, MarginHeatmap, PlacePanel, TrendPanel } from '@/components/performance'
import { Await, EmptyState } from '@/components/states'
import { NightDayTable } from '@/components/night-day-table'
import { Button } from '@/components/ui/primitives'
import { useKpis } from '@/lib/queries'
import { useAccess, useUser } from '@/lib/session'
import { useFilters } from '@/stores/filters'

export default function Overview() {
  const can = useAccess()
  const kpis = useKpis()
  const reset = useFilters((s) => s.reset)
  const finance = can('finance')
  const first = useUser().full_name.split(/\s+/)[0]
  return (
    <>
      <PageHeader title="Executive Overview">Welcome back, {first}. Delivered orders after cleaning; every card and chart follows the filters above.</PageHeader>
      <Await query={kpis} className="h-72">
        {(d) => d.empty ? <EmptyState hint="Night delivery started on 28 September 2026 and runs in 16 of 28 stores." action={<Button onClick={reset}>Reset filters</Button>} /> : <KpiGrid data={d} />}
      </Await>
      <InsightsPanel />
      <div className="grid gap-5 xl:grid-cols-2">
        <TrendPanel initial="orders" title="Orders and GMV" />
        {finance ? <TrendPanel initial="contribution_margin" title="Contribution margin" /> : <TrendPanel initial="on_time_pct" title="Service" />}
        <PlacePanel initial={finance ? 'contribution_margin' : 'gmv'} />
        <HourPanel />
        <div className="flex flex-col gap-5">
          {finance && <MarginHeatmap />}
          {can('experiment') && <GroupPanel />}
        </div>
        <NightDayTable className="h-fit" />
        <TrendPanel initial="refund_rate" title="Refunds" />
        {can('forecast') && <ForecastSummary />}
      </div>
    </>
  )
}
