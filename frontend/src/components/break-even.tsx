import { useMutation } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { Link } from 'react-router-dom'
import { send } from '@/lib/api'
import { inr, num, signed } from '@/lib/format'
import { useOptions } from '@/lib/queries'
import type { ScenarioInputs, ScenarioResult } from '@/lib/types'
import { Panel } from './panel'
import { ErrorState } from './states'
import { Button, Field, Input, Select } from './ui/primitives'

export function BreakEven() {
  const options = useOptions()
  const [city, setCity] = useState('')
  const [fee, setFee] = useState('25')
  const [store, setStore] = useState('0')
  const run = useMutation({
    mutationFn: () => send<{ data: ScenarioResult }>('POST', '/analytics/scenarios/simulate', { ...(city ? { city } : {}), delivery_fee_subsidy_inr: 25 - Number(fee), fee_response: 'full_period', store_cost_change_pct: Number(store) } satisfies ScenarioInputs),
  })
  const r = run.data?.data
  const be = r?.projected.break_even
  return (
    <Panel title="Break-even calculator" hint="How many orders a night store needs. Orders react to the fee as they did in the experiment." footer={<>Modelled, not observed. More levers are in the <Link className="text-brand underline" to="/app/scenarios">Scenario Simulator</Link>.</>}>
      <form className="grid items-end gap-3 sm:grid-cols-4" onSubmit={(e: FormEvent) => { e.preventDefault(); run.mutate() }}>
        <Field label="City"><Select value={city} onChange={(e) => setCity(e.target.value)}><option value="">All cities</option>{options.data?.cities.map((c) => <option key={c}>{c}</option>)}</Select></Field>
        <Field label="Night delivery fee (INR)"><Input type="number" min={0} max={25} step={1} required value={fee} onChange={(e) => setFee(e.target.value)} /></Field>
        <Field label="Store cost change (%)"><Input type="number" min={-100} max={500} required value={store} onChange={(e) => setStore(e.target.value)} /></Field>
        <Button type="submit" variant="primary" disabled={run.isPending}>{run.isPending ? 'Calculating' : 'Calculate'}</Button>
      </form>
      {run.isError && <ErrorState error={run.error} className="py-4" />}
      {r && be && (
        <dl className="mt-5 grid gap-4 text-sm sm:grid-cols-3" aria-live="polite">
          <div><dt className="text-muted">Orders needed per store and night</dt><dd className="text-lg font-semibold tabular-nums">{be.orders_per_store_night === null ? 'Not reachable' : num(be.orders_per_store_night, 1)}</dd></div>
          <div><dt className="text-muted">Projected orders per store and night</dt><dd className="text-lg font-semibold tabular-nums">{num(r.projected.orders_per_store_night, 1)}</dd>
            {be.demand_change_needed_pct !== null && <dd className="text-xs text-muted">{be.demand_change_needed_pct > 0 ? `${signed(be.demand_change_needed_pct)} more needed` : 'Break-even reached'}</dd>}</div>
          <div><dt className="text-muted">Projected eight-week margin</dt><dd className={`text-lg font-semibold tabular-nums ${r.margin_positive ? 'text-good' : 'text-bad'}`}>{inr(r.projected.contribution_margin)}</dd></div>
        </dl>
      )}
    </Panel>
  )
}
