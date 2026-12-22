import { ChevronLeft, ChevronRight, Download } from 'lucide-react'
import { useEffect, useState } from 'react'
import { toast } from 'sonner'
import { download } from '@/lib/api'
import { GROUP_LABEL, num } from '@/lib/format'
import { useFilterParams, useOrders } from '@/lib/queries'
import { Panel } from './panel'
import { Await } from './states'
import { type Column, DataTable } from './table'
import { Badge, Button } from './ui/primitives'

type OrderRow = Record<string, string | number | boolean | null>
export const ORDER_COLUMNS: Column<OrderRow>[] = [
  { key: 'order_id', label: 'Order' },
  { key: 'created_at_ist', label: 'Placed (IST)', render: (r) => <span className="whitespace-nowrap">{String(r.created_at_ist).replace('T', ' ').slice(0, 16)}</span> },
  { key: 'city', label: 'City' },
  { key: 'store_id', label: 'Store' },
  { key: 'period', label: 'Period' },
  { key: 'experiment_group', label: 'Group', render: (r) => <span className="whitespace-nowrap">{GROUP_LABEL[String(r.experiment_group)] ?? '–'}</span> },
  { key: 'gmv', label: 'GMV', unit: 'inr' },
  { key: 'discount', label: 'Discount', unit: 'inr' },
  { key: 'delivery_fee', label: 'Fee', unit: 'inr' },
  { key: 'refund_amount', label: 'Refund', unit: 'inr' },
  { key: 'delivered_minutes', label: 'Minutes', align: 'right', render: (r) => <span>{r.delivered_minutes} / {r.promised_minutes}</span> },
  { key: 'on_time', label: 'On time', render: (r) => <Badge tone={r.on_time ? 'good' : 'warn'}>{r.on_time ? 'yes' : 'late'}</Badge> },
  { key: 'contribution_margin', label: 'Margin', unit: 'inr' },
]

const PAGE = 25
export function OrdersPanel() {
  const params = useFilterParams()
  const selection = JSON.stringify(params)
  const [page, setPage] = useState(0)
  const [sort, setSort] = useState({ key: 'created_at_ist', descending: true })
  const [busy, setBusy] = useState(false)
  useEffect(() => setPage(0), [selection])
  const q = useOrders({ limit: PAGE, offset: page * PAGE, sort: sort.key, descending: sort.descending })
  const save = async () => {
    setBusy(true)
    try {
      const r = await download('/dashboard/export', { ...params, dataset: 'orders' })
      toast.success(r.truncatedTo ? `Downloaded the latest ${num(Number(r.truncatedTo))} orders. Narrow the filters to get them all.` : 'Orders downloaded')
    } catch (e) {
      toast.error((e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <Panel title="Orders in this selection" hint="Every order behind the numbers above. Margin includes the order's share of night store cost."
      action={<Button size="sm" disabled={busy || !q.data?.total} onClick={() => void save()}><Download />{busy ? 'Preparing' : 'Export CSV'}</Button>}>
      <Await query={q} empty={(d) => d.total === 0}>
        {(d) => <>
          <DataTable caption="Orders" columns={ORDER_COLUMNS.filter((c) => d.columns.includes(c.key))} rows={d.rows} sort={sort}
            onSort={(key) => { setSort((s) => ({ key, descending: s.key === key ? !s.descending : true })); setPage(0) }} />
          <nav aria-label="Pages" className="mt-3 flex items-center justify-between gap-3 text-xs text-muted">
            <span>{num(d.offset + 1)} to {num(Math.min(d.offset + d.rows.length, d.total))} of {num(d.total)}</span>
            <span className="flex gap-1">
              <Button size="sm" disabled={page === 0} onClick={() => setPage(page - 1)} aria-label="Previous page"><ChevronLeft /></Button>
              <Button size="sm" disabled={(page + 1) * PAGE >= d.total} onClick={() => setPage(page + 1)} aria-label="Next page"><ChevronRight /></Button>
            </span>
          </nav>
        </>}
      </Await>
    </Panel>
  )
}
