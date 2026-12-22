import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Copy, Plus, Save, Trash2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { toast } from 'sonner'
import { Bars, COLORS } from '@/components/charts'
import { PageHeader, Panel } from '@/components/panel'
import { Await } from '@/components/states'
import { CsvButton, DataTable } from '@/components/table'
import { Button, Card, Field, Input, Popover, Select } from '@/components/ui/primitives'
import { send } from '@/lib/api'
import { inr, num, pct, signed } from '@/lib/format'
import { useAnalysis, useOptions } from '@/lib/queries'
import type { ScenarioBaseline, ScenarioInputs, ScenarioResult } from '@/lib/types'
import { useSavedViews } from '@/lib/views'
import { cn } from '@/lib/utils'

export interface Draft { name: string; inputs: ScenarioInputs }
type NumericKey = Exclude<keyof ScenarioInputs, 'city' | 'fee_response'>
interface Lever { key: NumericKey; label: string; min: number; max: number; step: number; unit: string; base: (b: ScenarioBaseline) => number; hint: string }
const LEVERS: Lever[] = [
  { key: 'delivery_fee_subsidy_inr', label: 'Delivery fee subsidy per order', min: 0, max: 25, step: 1, unit: ' INR', base: (b) => b.average_subsidy, hint: '0 = everyone pays 25, 25 = free for everyone' },
  { key: 'night_demand_change_pct', label: 'Night demand', min: -50, max: 150, step: 5, unit: '%', base: () => 0, hint: 'Change in night orders' },
  { key: 'rider_cost_change_pct', label: 'Rider cost', min: -50, max: 50, step: 5, unit: '%', base: () => 0, hint: 'INR 58 per night order today' },
  { key: 'packaging_cost_change_pct', label: 'Packaging cost', min: -50, max: 100, step: 5, unit: '%', base: () => 0, hint: 'INR 7 per order today' },
  { key: 'store_cost_change_pct', label: 'Store operating cost', min: -100, max: 100, step: 5, unit: '%', base: () => 0, hint: 'INR 2,300 per store and night today' },
  { key: 'discount_rate_pct', label: 'Discount rate', min: 0, max: 20, step: 0.5, unit: '%', base: (b) => 100 * b.discount_rate, hint: 'Discounts as % of GMV' },
  { key: 'repeat_rate_pct', label: 'Repeat-order rate', min: 0, max: 100, step: 1, unit: '%', base: (b) => 100 * b.repeat_rate, hint: 'Night customers ordering twice or more' },
]
const START: Draft[] = [{ name: 'Charge the fee', inputs: { delivery_fee_subsidy_inr: 0, fee_response: 'full_period' } }, { name: 'Free for everyone', inputs: { delivery_fee_subsidy_inr: 25, fee_response: 'full_period' } }]

function useDebounced<T>(value: T, ms: number) {
  const [v, set] = useState(value)
  useEffect(() => {
    const t = setTimeout(() => set(value), ms)
    return () => clearTimeout(t)
  }, [value, ms])
  return v
}

function SaveLoad({ draft, onLoad }: { draft: Draft; onLoad: (d: Draft) => void }) {
  const saved = useSavedViews('scenario')
  const client = useQueryClient()
  const act = (work: Promise<unknown>, done: string) => work.then(() => { void client.invalidateQueries({ queryKey: ['views'] }); toast.success(done) }, (e: Error) => toast.error(e.message))
  return (
    <>
      <Button size="sm" onClick={() => void act(send('POST', '/views', { kind: 'scenario', name: draft.name, payload: draft.inputs }), 'Scenario saved')}><Save />Save</Button>
      <Popover trigger={<Button size="sm">Open saved</Button>}>
        {saved.data?.length ? saved.data.map((s) => (
          <div key={s.id} className="flex items-center"><button type="button" className="flex-1 truncate rounded-lg px-2 py-1.5 text-left text-sm hover:bg-raised" onClick={() => onLoad({ name: s.name, inputs: s.payload })}>{s.name}</button>
            <Button size="icon" variant="ghost" aria-label={`Delete scenario ${s.name}`} onClick={() => void act(send('DELETE', `/views/${s.id}`), 'Scenario deleted')}><Trash2 /></Button></div>
        )) : <p className="p-2 text-xs text-muted">No saved scenarios yet.</p>}
      </Popover>
    </>
  )
}

export default function Scenarios() {
  const [drafts, setDrafts] = useState<Draft[]>(START)
  const [index, setIndex] = useState(0)
  const draft = drafts[index]!
  const options = useOptions()
  const baseline = useAnalysis<ScenarioBaseline>('/analytics/scenarios/baseline', { city: draft.inputs.city ?? null })
  const settled = useDebounced(drafts, 350)
  const compare = useQuery({ queryKey: ['scenarios', settled], queryFn: () => send<{ data: ScenarioResult[] }>('POST', '/scenarios/compare', { scenarios: settled.map((d) => ({ ...d, name: d.name.trim() || 'Untitled' })) }).then((r) => r.data), placeholderData: (p) => p })
  const change = (patch: Partial<Draft>) => setDrafts(drafts.map((d, i) => (i === index ? { ...d, ...patch } : d)))
  const setInput = (key: keyof ScenarioInputs, v: ScenarioInputs[keyof ScenarioInputs]) => {
    const inputs = { ...draft.inputs, [key]: v }
    if (v === undefined) delete inputs[key]
    change({ inputs })
  }
  const add = (d: Draft) => { setDrafts([...drafts, d]); setIndex(drafts.length) }
  const base = baseline.data
  return (
    <>
      <PageHeader title="Scenario Simulator">What would the eight weeks since launch have earned under other conditions? Everything you change here is an assumption. Night delivery only.</PageHeader>
      <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Scenarios">
        {drafts.map((d, i) => <Button key={i} size="sm" aria-pressed={i === index} className={cn(i === index && 'border-brand/60 text-brand')} onClick={() => setIndex(i)}>{d.name || 'Untitled'}</Button>)}
        <Button size="sm" variant="ghost" disabled={drafts.length >= 6} onClick={() => add({ name: `Scenario ${drafts.length + 1}`, inputs: {} })}><Plus />Add</Button>
      </div>
      <div className="grid grid-cols-[minmax(0,1fr)] gap-5 xl:grid-cols-[minmax(0,26rem)_minmax(0,1fr)]">
        <Card className="space-y-4 p-4 sm:p-5">
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Scenario name"><Input value={draft.name} maxLength={60} onChange={(e) => change({ name: e.target.value })} /></Field>
            <Field label="City"><Select value={draft.inputs.city ?? ''} onChange={(e) => setInput('city', e.target.value || undefined)}><option value="">All cities</option>{options.data?.cities.map((c) => <option key={c}>{c}</option>)}</Select></Field>
          </div>
          {LEVERS.map((l) => {
            const v = draft.inputs[l.key]
            const shown = v ?? (base ? l.base(base) : l.min)
            return (
              <div key={l.key}>
                <div className="flex items-baseline justify-between gap-2 text-sm">
                  <label htmlFor={l.key} className="font-medium">{l.label}</label>
                  <span className={cn('tabular-nums', v === undefined && 'text-muted')}>{v === undefined && l.key.endsWith('_change_pct') ? 'no change' : `${l.key.endsWith('_change_pct') ? signed(shown, 0, '') : num(shown, l.step < 1 || v === undefined ? 1 : 0)}${l.unit}${v === undefined ? ' (observed)' : ''}`}</span>
                </div>
                <input id={l.key} type="range" min={l.min} max={l.max} step={l.step} value={shown} onChange={(e) => setInput(l.key, Number(e.target.value))} aria-describedby={`${l.key}-hint`} className="mt-1.5 w-full accent-[var(--brand)]" />
                <p id={`${l.key}-hint`} className="flex justify-between text-xs text-muted"><span>{l.hint}</span>{v !== undefined && <button type="button" className="text-brand hover:underline" onClick={() => setInput(l.key, undefined)}>Use observed</button>}</p>
              </div>
            )
          })}
          <Field label="How orders react to the fee" hint="Applies when you set a subsidy. Amounts between 0 and 25 were never tested.">
            <Select value={draft.inputs.fee_response ?? 'none'} onChange={(e) => setInput('fee_response', e.target.value as ScenarioInputs['fee_response'])}>
              <option value="full_period">As measured over all eight weeks</option><option value="late_period">As measured in the last four weeks</option><option value="none">Not at all</option>
            </Select>
          </Field>
          <div className="flex flex-wrap gap-2 border-t border-line pt-4">
            <SaveLoad draft={draft} onLoad={(d) => (drafts.length < 6 ? add(d) : change(d))} />
            <Button size="sm" disabled={drafts.length >= 6} onClick={() => add({ name: `${draft.name} copy`.slice(0, 60), inputs: draft.inputs })}><Copy />Copy</Button>
            <Button size="sm" variant="danger" disabled={drafts.length === 1} onClick={() => { setDrafts(drafts.filter((_, i) => i !== index)); setIndex(0) }}><Trash2 />Remove</Button>
          </div>
        </Card>
        <Await query={compare} className="h-[34rem]">
          {(results) => {
            const current = results[Math.min(index, results.length - 1)]!
            const p = current.projected
            const rows = results.map((r) => ({ name: r.name, city: r.observed.city, orders: r.projected.orders, per_order: r.projected.contribution_margin_per_order, margin: r.projected.contribution_margin, change: r.change_in_contribution_margin, need: r.projected.break_even.orders_per_store_night, have: r.projected.orders_per_store_night }))
            const fee = p.break_even.average_delivery_fee
            return (
              <div className="min-w-0 space-y-5">
                <Panel title="Projected margin over eight weeks" action={<CsvButton name="scenarios" columns={['name', 'city', 'orders', 'per_order', 'margin', 'change', 'need', 'have']} rows={rows} />} footer="Grey is observed. The other bars are modelled.">
                  <Bars label="Contribution margin by scenario" unit="inr" horizontal showValues x="name" series={[{ key: 'margin', name: 'Contribution margin', color: COLORS.pos }]} signColors data={[{ name: 'Observed', margin: current.observed.contribution_margin, observed: true }, ...rows]} />
                  <DataTable className="mt-4" caption="Scenario comparison" rows={rows} columns={[
                    { key: 'name', label: 'Scenario' }, { key: 'city', label: 'City' }, { key: 'orders', label: 'Orders', unit: 'count' }, { key: 'margin', label: 'Margin', align: 'right', render: (r) => <span className={r.margin < 0 ? 'text-bad' : 'text-good'}>{inr(r.margin)}</span> },
                    { key: 'change', label: 'Against observed', align: 'right', render: (r) => `${r.change > 0 ? '+' : ''}${inr(r.change)}` }, { key: 'per_order', label: 'Per order', unit: 'inr' }, { key: 'be', label: 'Orders per store-night (needed)', align: 'right', render: (r) => `${num(r.have, 1)} (${num(r.need, 1)})` },
                  ]} />
                </Panel>
                <div className="grid gap-5 2xl:grid-cols-2">
                  <Panel title={`Break-even for ${current.name}`} hint="The value each lever would need on its own to bring the margin to zero.">
                    <DataTable caption="Break-even" rows={[
                      { what: 'Change in demand', now: '–', need: p.break_even.demand_change_needed_pct === null ? 'not reachable' : signed(p.break_even.demand_change_needed_pct) },
                      { what: 'Average delivery fee', now: inr(25 - (current.changed_inputs.includes('delivery_fee_subsidy_inr') ? (drafts[Math.min(index, results.length - 1)]?.inputs.delivery_fee_subsidy_inr ?? current.observed.average_subsidy) : current.observed.average_subsidy), 2), need: fee === undefined ? '–' : `${inr(fee, 2)}${p.break_even.reachable_within_list_fee ? '' : ', above the 25 fee'}` },
                      { what: 'Average order value', now: inr(current.observed.aov, 2), need: inr(p.break_even.average_order_value, 2) },
                      { what: 'Store cost per night', now: inr(p.night_store_cost / current.observed.store_nights), need: inr(p.break_even.store_cost_per_store_night) },
                      { what: 'Rider cost per order', now: inr(p.orders ? p.rider_cost / p.orders : null, 2), need: p.break_even.rider_cost_per_order == null ? 'not reachable' : inr(p.break_even.rider_cost_per_order, 2) },
                    ]} columns={[{ key: 'what', label: 'Lever' }, { key: 'now', label: 'In scenario', align: 'right' }, { key: 'need', label: 'Break-even', align: 'right' }]} />
                  </Panel>
                  <Panel title="Observed and assumed">
                    <p className="text-sm"><b>Observed:</b> {num(current.observed.orders)} orders, {inr(current.observed.aov, 2)} average basket, {pct(100 * current.observed.repeat_rate)} repeat rate, {num(current.observed.store_nights)} store-nights.</p>
                    <p className="mt-3 text-sm font-medium">Assumed</p>
                    <ul className="mt-1 list-disc space-y-1 pl-5 text-sm">{current.assumptions.map((a) => <li key={a}>{a}</li>)}</ul>
                  </Panel>
                </div>
              </div>
            )
          }}
        </Await>
      </div>
    </>
  )
}
