import { NightDayTable } from '@/components/night-day-table'
import { PageHeader, Stat } from '@/components/panel'
import { HourPanel, TrendPanel } from '@/components/performance'
import { Await } from '@/components/states'
import { inr, num, pct } from '@/lib/format'
import { useBreakdown } from '@/lib/queries'
import { useAccess } from '@/lib/session'

export default function NightVsDay() {
  const finance = useAccess()('finance')
  const q = useBreakdown(['period'], { period: null })
  return (
    <>
      <PageHeader title="Night vs Day">Night is 00:00 up to 04:00 IST. This page always shows both periods and ignores the time-of-day filter in its comparison.</PageHeader>
      <Await query={q} className="h-24" empty={(d) => !d.rows.length}>
        {(d) => {
          const night = d.rows.find((r) => r.period === 'night'), daytime = d.rows.find((r) => r.period === 'day')
          const share = night ? (100 * night.orders) / (night.orders + (daytime?.orders ?? 0)) : 0
          return (
            <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
              <Stat label="Night share of orders" value={pct(share, 2)} sub={`${num(night?.orders ?? 0)} night orders`} />
              {finance && <Stat label="Night margin per order" value={inr(night?.margin_per_order, 2)} tone={(night?.margin_per_order ?? 0) < 0 ? 'bad' : undefined} sub={`Day: ${inr(daytime?.margin_per_order, 2)}`} />}
              <Stat label="Night basket" value={inr(night?.aov, 2)} sub={`Day: ${inr(daytime?.aov, 2)}`} />
              <Stat label="Night delivery time" value={`${num(night?.avg_delivery_minutes, 1)} min`} sub={`Day: ${num(daytime?.avg_delivery_minutes, 1)} min`} />
            </div>
          )
        }}
      </Await>
      <div className="grid gap-5 xl:grid-cols-2">
        <NightDayTable />
        <TrendPanel initial={finance ? 'margin_per_order' : 'aov'} title="Weekly comparison" />
        <HourPanel className="xl:col-span-2" initial="orders" />
      </div>
    </>
  )
}
