import { AnomaliesPanel } from '@/components/insights'
import { KpiGrid } from '@/components/kpi'
import { OrdersPanel } from '@/components/orders-table'
import { PageHeader } from '@/components/panel'
import { HourPanel, PlacePanel, TrendPanel } from '@/components/performance'
import { Await } from '@/components/states'
import { useKpis } from '@/lib/queries'

const SHOWN = ['orders', 'gmv', 'aov', 'on_time_pct', 'refund_rate', 'avg_delivery_minutes']
export default function Orders() {
  const kpis = useKpis()
  return (
    <>
      <PageHeader title="Orders Analytics">Volume, value and service. Select a week, city or hour in a chart to go deeper.</PageHeader>
      <Await query={kpis} className="h-32">{(d) => <KpiGrid data={{ ...d, kpis: d.kpis.filter((k) => SHOWN.includes(k.key)) }} />}</Await>
      <div className="grid gap-5 xl:grid-cols-2">
        <TrendPanel initial="orders" className="xl:col-span-2" />
        <PlacePanel initial="orders" />
        <HourPanel />
      </div>
      <OrdersPanel />
      <AnomaliesPanel />
    </>
  )
}
