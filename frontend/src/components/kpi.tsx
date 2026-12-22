import { ArrowDownRight, ArrowUpRight, Clock, Coins, Info, type LucideIcon, Minus, MoonStar, Package, Percent, Receipt, Repeat, ShoppingBag, Timer, Undo2, Wallet } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { compact, day, full, signed } from '@/lib/format'
import { useOrders } from '@/lib/queries'
import type { Kpi, KpiResponse } from '@/lib/types'
import { cn } from '@/lib/utils'
import { ORDER_COLUMNS } from './orders-table'
import { Await } from './states'
import { DataTable } from './table'
import { Button, Card, Dialog, Tip } from './ui/primitives'

function Change({ kpi }: { kpi: Kpi }) {
  if (kpi.change === null) return <span className="text-xs text-muted">no comparison period</span>
  const flat = Math.abs(kpi.change) < 0.05
  const good = kpi.higher_is_better === null || flat ? null : kpi.change > 0 === kpi.higher_is_better
  const Icon = flat ? Minus : kpi.change > 0 ? ArrowUpRight : ArrowDownRight
  return (
    <span className={cn('inline-flex items-center gap-0.5 text-xs font-medium', good === null ? 'text-muted' : good ? 'text-good' : 'text-bad')}>
      <Icon className="size-3.5" aria-hidden />{signed(kpi.change, 1, kpi.change_unit === 'points' ? ' pts' : '%')}
    </span>
  )
}

const ICONS: Record<string, LucideIcon> = {
  orders: Package, gmv: ShoppingBag, net_gmv: Receipt, net_revenue: Coins, contribution_margin: Wallet, margin_per_order: Percent, aov: ShoppingBag,
  night_share: MoonStar, repeat_rate: Repeat, on_time_pct: Clock, refund_rate: Undo2, avg_delivery_minutes: Timer,
}

export function KpiCard({ kpi, onOpen }: { kpi: Kpi; onOpen: () => void }) {
  const loss = kpi.unit === 'inr' && (kpi.value ?? 0) < 0
  const Icon = ICONS[kpi.key] ?? Package
  const night = kpi.key === 'night_share' || kpi.key === 'repeat_rate'
  return (
    <Card className="group relative transition-colors hover:border-brand/60">
      <button type="button" onClick={onOpen} aria-label={`${kpi.name}: ${full(kpi.value, kpi.unit)}. Show calculation`} className="block w-full rounded-xl p-4 text-left">
        <span className="flex items-center gap-2 pr-6 text-xs font-medium text-muted">
          <span aria-hidden className={cn('grid size-6 shrink-0 place-items-center rounded-md', night ? 'bg-accent/12 text-accent' : 'bg-brand/12 text-brand')}><Icon className="size-3.5" /></span>
          <span className="truncate">{kpi.name}</span>
        </span>
        <span className={cn('mt-2.5 block text-xl font-semibold tabular-nums tracking-tight sm:text-2xl', loss && 'text-bad')}>{compact(kpi.value, kpi.unit)}</span>
        <span className="mt-1.5 block"><Change kpi={kpi} /></span>
      </button>
      <Tip text={<><b className="font-semibold">{kpi.name}.</b> {kpi.definition}</>}>
        <button type="button" aria-label={`What is ${kpi.name}?`} className="absolute right-2.5 top-3.5 grid size-6 place-items-center rounded-md text-muted hover:text-ink"><Info className="size-3.5" /></button>
      </Tip>
    </Card>
  )
}

function Records({ night }: { night: boolean }) {
  const q = useOrders({ limit: 8, offset: 0, sort: 'created_at_ist', descending: true }, night ? { period: 'night' } : {})
  return (
    <Await query={q} empty={(d) => d.total === 0} className="h-40">
      {(d) => <>
        <DataTable caption="Latest contributing orders" columns={ORDER_COLUMNS.filter((c) => d.columns.includes(c.key))} rows={d.rows} />
        <p className="mt-2 text-xs text-muted">Latest 8 of {d.total.toLocaleString('en-US')} orders in this selection.</p>
      </>}
    </Await>
  )
}

export function KpiGrid({ data }: { data: KpiResponse }) {
  const [open, setOpen] = useState<string | null>(null)
  const kpi = data.kpis.find((k) => k.key === open)
  return (
    <>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-4 2xl:grid-cols-6">
        {data.kpis.map((k) => <KpiCard key={k.key} kpi={k} onOpen={() => setOpen(k.key)} />)}
      </div>
      <p className="mt-3 text-xs text-muted">
        {data.comparison_period ? `Changes compare with ${day(data.comparison_period.from)} to ${day(data.comparison_period.to, true)}, the equally long period before. ` : 'The data holds no equally long earlier period to compare with. '}
        {data.kpis.some((k) => k.key === 'contribution_margin') && data.cost_basis.note} Select a card to see its calculation.
      </p>
      <Dialog open={!!kpi} onOpenChange={(o) => !o && setOpen(null)} title={kpi?.name ?? ''} description={kpi?.definition}>
        {kpi && (
          <div className="space-y-5 text-sm">
            <dl className="grid gap-x-6 gap-y-3 sm:grid-cols-[8rem_1fr]">
              <dt className="text-muted">Value</dt><dd className="font-semibold tabular-nums">{full(kpi.value, kpi.unit)}</dd>
              <dt className="text-muted">Formula</dt><dd>{kpi.formula}</dd>
              {kpi.denominator !== null && <>
                <dt className="text-muted">Calculation</dt>
                <dd className="tabular-nums">
                  {full(kpi.numerator, kpi.unit === 'inr' || kpi.numerator_label === 'Refunds' ? 'inr' : 'count')} <span className="text-muted">({kpi.numerator_label.toLowerCase()})</span> ÷{' '}
                  {full(kpi.denominator, kpi.denominator_label === 'GMV' ? 'inr' : 'count')} <span className="text-muted">({kpi.denominator_label.toLowerCase()})</span>
                </dd>
              </>}
              {kpi.previous !== null && <><dt className="text-muted">Earlier period</dt><dd className="tabular-nums">{full(kpi.previous, kpi.unit)}</dd></>}
              <dt className="text-muted">Source</dt><dd className="break-words font-mono text-xs">{kpi.source}</dd>
              {(kpi.key === 'contribution_margin' || kpi.key === 'margin_per_order') && <><dt className="text-muted">Store cost</dt><dd>{data.cost_basis.note}</dd></>}
            </dl>
            <div>
              <h3 className="mb-2 font-semibold">Contributing orders</h3>
              <Records night={kpi.key === 'repeat_rate'} />
            </div>
            <Button asChild><Link to="/app/orders">Open all orders</Link></Button>
          </div>
        )}
      </Dialog>
    </>
  )
}
