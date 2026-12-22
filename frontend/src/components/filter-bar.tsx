import { useQueryClient } from '@tanstack/react-query'
import { Bookmark, Check, ChevronDown, Download, RotateCcw, SlidersHorizontal, Trash2 } from 'lucide-react'
import { type FormEvent, type ReactNode, useState } from 'react'
import { toast } from 'sonner'
import { useShallow } from 'zustand/react/shallow'
import { download, send } from '@/lib/api'
import { day, GROUP_LABEL, hourLabel } from '@/lib/format'
import { useFilterParams, useOptions } from '@/lib/queries'
import type { Options, SavedView } from '@/lib/types'
import { cn } from '@/lib/utils'
import { useSavedViews } from '@/lib/views'
import { activeCount, type FilterValues, fromPayload, pick, useFilters } from '@/stores/filters'
import { Button, Dialog, Field, Input, Popover, Segmented, Select } from './ui/primitives'

function MultiSelect<V extends string | number>({ label, values, options, onChange }: { label: string; values: V[]; options: { value: V; label: string; group?: string }[]; onChange: (v: V[]) => void }) {
  const toggle = (v: V) => onChange(values.includes(v) ? values.filter((x) => x !== v) : [...values, v])
  const text = !values.length ? label : values.length === 1 ? (options.find((o) => o.value === values[0])?.label ?? String(values[0])) : `${label}: ${values.length}`
  return (
    <Popover trigger={<Button size="sm" className={cn('max-w-44', values.length && 'border-brand/60 text-brand')} aria-label={`${label} filter, ${values.length ? `${values.length} selected` : 'all'}`}><span className="truncate">{text}</span><ChevronDown /></Button>}>
      <div role="group" aria-label={label}>
        {options.map((o, i) => (
          <div key={o.value}>
            {o.group && o.group !== options[i - 1]?.group && <p className="px-2 pb-1 pt-2 text-[11px] font-medium text-muted">{o.group}</p>}
            <button type="button" role="checkbox" aria-checked={values.includes(o.value)} onClick={() => toggle(o.value)} className="flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left text-sm hover:bg-raised">
              <span aria-hidden className={cn('grid size-4 shrink-0 place-items-center rounded border border-line', values.includes(o.value) && 'border-brand bg-brand text-brand-ink')}>{values.includes(o.value) && <Check className="size-3" />}</span>
              {o.label}
            </button>
          </div>
        ))}
      </div>
      {values.length > 0 && <Button variant="ghost" size="sm" className="mt-1 w-full" onClick={() => onChange([])}>Clear</Button>}
    </Popover>
  )
}

function Controls({ f, set, o }: { f: FilterValues; set: (p: Partial<FilterValues>) => void; o: Options }) {
  const stores = o.stores.filter((s) => !f.city.length || f.city.includes(s.city))
  const hours = Array.from({ length: 24 }, (_, h) => h)
  const hoursActive = f.hour_from !== null || f.hour_to !== null
  return (
    <>
      <Popover className="w-72 space-y-3 p-3" trigger={
        <Button size="sm" className={cn(f.range !== 'launch' && 'border-brand/60 text-brand')} aria-label="Date range filter">
          {f.range === 'launch' ? 'Since launch' : f.range === 'all' ? 'All 16 weeks' : `${f.date_from ? day(f.date_from) : 'Start'} to ${f.date_to ? day(f.date_to) : 'end'}`}<ChevronDown />
        </Button>}>
        <Segmented label="Date range" value={f.range} onChange={(range) => set(range === 'custom' ? { range, date_from: o.launch_date, date_to: o.last_date } : { range, date_from: null, date_to: null })}
          options={[{ value: 'launch', label: 'Since launch' }, { value: 'all', label: 'All' }, { value: 'custom', label: 'Custom' }]} />
        {f.range === 'custom' && (
          <div className="grid grid-cols-2 gap-2">
            <Field label="From"><Input type="date" min={o.first_date} max={f.date_to ?? o.last_date} value={f.date_from ?? ''} onChange={(e) => set({ date_from: e.target.value || null })} /></Field>
            <Field label="To"><Input type="date" min={f.date_from ?? o.first_date} max={o.last_date} value={f.date_to ?? ''} onChange={(e) => set({ date_to: e.target.value || null })} /></Field>
          </div>
        )}
        <p className="text-xs text-muted">Night delivery launched on {day(o.launch_date, true)}.</p>
      </Popover>
      <MultiSelect label="Week" values={f.week} onChange={(week) => set({ week })}
        options={o.weeks.map((w) => ({ value: w.week, label: `Week ${w.week} (${day(w.start)} to ${day(w.end)})`, group: w.since_launch ? 'Since launch' : 'Before launch' }))} />
      <MultiSelect label="City" values={f.city} onChange={(city) => set({ city })} options={o.cities.map((c) => ({ value: c, label: c }))} />
      <MultiSelect label="Store" values={f.store} onChange={(store) => set({ store })} options={stores.map((s) => ({ value: s.store_id, label: s.night_enabled ? `${s.store_id} (open at night)` : s.store_id, group: s.city }))} />
      <Segmented label="Time of day" value={f.period ?? 'all'} onChange={(p) => set({ period: p === 'all' ? null : p })} options={[{ value: 'all', label: 'All' }, { value: 'night', label: 'Night' }, { value: 'day', label: 'Day' }]} />
      <Popover className="w-64 space-y-3 p-3" trigger={<Button size="sm" className={cn(hoursActive && 'border-brand/60 text-brand')} aria-label="Hour filter">{hoursActive ? `${hourLabel(f.hour_from ?? 0)} to ${hourLabel((f.hour_to ?? 23) + 1)}` : 'Hour'}<ChevronDown /></Button>}>
        <div className="grid grid-cols-2 gap-2">
          <Field label="From"><Select value={f.hour_from ?? ''} onChange={(e) => set({ hour_from: e.target.value === '' ? null : Number(e.target.value) })}>
            <option value="">Any</option>{hours.filter((h) => h <= (f.hour_to ?? 23)).map((h) => <option key={h} value={h}>{hourLabel(h)}</option>)}</Select></Field>
          <Field label="Until end of"><Select value={f.hour_to ?? ''} onChange={(e) => set({ hour_to: e.target.value === '' ? null : Number(e.target.value) })}>
            <option value="">Any</option>{hours.filter((h) => h >= (f.hour_from ?? 0)).map((h) => <option key={h} value={h}>{hourLabel(h)}</option>)}</Select></Field>
        </div>
        {hoursActive && <Button size="sm" variant="ghost" className="w-full" onClick={() => set({ hour_from: null, hour_to: null })}>Clear</Button>}
      </Popover>
      <Select aria-label="Experiment group filter" className={cn('h-8 w-auto text-xs font-medium', f.group && 'border-brand/60 text-brand')} value={f.group ?? ''} onChange={(e) => set({ group: (e.target.value || null) as FilterValues['group'] })}>
        <option value="">Both groups</option>{o.groups.map((g) => <option key={g} value={g}>{GROUP_LABEL[g]}</option>)}
      </Select>
      <MultiSelect label="Cohort" values={f.cohort} onChange={(cohort) => set({ cohort })}
        options={[...o.cohorts.map((c) => ({ value: c, label: `First night order in week ${c}` })), { value: 0, label: 'Never ordered at night' }]} />
    </>
  )
}

function Views({ options }: { options: Options }) {
  const views = useSavedViews('filters')
  const client = useQueryClient()
  const params = useFilterParams()
  const replace = useFilters((s) => s.replace)
  const [name, setName] = useState('')
  const refresh = () => client.invalidateQueries({ queryKey: ['views'] })
  const run = async (work: Promise<unknown>, done: string) => {
    try {
      await work
      await refresh()
      toast.success(done)
      return true
    } catch (e) {
      toast.error((e as Error).message)
      return false
    }
  }
  const save = async (e: FormEvent) => {
    e.preventDefault()
    const payload = Object.fromEntries(Object.entries(params ?? {}).filter(([, v]) => v !== null && !(Array.isArray(v) && !v.length)))
    if (await run(send('POST', '/views', { kind: 'filters', name: name.trim(), payload }), 'View saved')) setName('')
  }
  return (
    <Popover align="end" className="w-72 p-3" trigger={<Button size="sm" variant="ghost" aria-label="Saved views"><Bookmark /><span className="max-xl:hidden">Views</span></Button>}>
      <h2 className="text-sm font-semibold">Saved views</h2>
      <ul className="my-2 space-y-0.5">
        {views.data?.map((v: SavedView) => (
          <li key={v.id} className="flex items-center">
            <button type="button" className="flex-1 truncate rounded-lg px-2 py-1.5 text-left text-sm hover:bg-raised" onClick={() => replace(fromPayload(v.payload, options))}>{v.name}</button>
            <Button variant="ghost" size="icon" aria-label={`Delete view ${v.name}`} onClick={() => void run(send('DELETE', `/views/${v.id}`), 'View deleted')}><Trash2 /></Button>
          </li>
        ))}
        {views.data?.length === 0 && <li className="px-2 py-1 text-xs text-muted">Save the current filters to open them again later.</li>}
        {views.isError && <li className="px-2 py-1 text-xs text-bad">{views.error.message}</li>}
      </ul>
      <form onSubmit={(e) => void save(e)} className="flex gap-2">
        <Input aria-label="Name of the view" placeholder="Name" maxLength={80} required value={name} onChange={(e) => setName(e.target.value)} />
        <Button type="submit" variant="primary" disabled={!name.trim()}>Save</Button>
      </form>
    </Popover>
  )
}

export function FilterBar() {
  const f = useFilters(useShallow(pick))
  const { set, reset } = useFilters(useShallow((s) => ({ set: s.set, reset: s.reset })))
  const options = useOptions()
  const params = useFilterParams()
  const [sheet, setSheet] = useState(false)
  const count = activeCount(f)
  if (options.isError) return <p role="alert" className="border-t border-line px-6 py-2 text-xs text-bad">Filters could not be loaded. {options.error.message} <button type="button" className="underline" onClick={() => void options.refetch()}>Try again</button></p>
  if (!options.data) return <div className="h-12 border-t border-line" aria-hidden />
  const controls: ReactNode = <Controls f={f} set={set} o={options.data} />
  const save = () => download('/dashboard/export', { ...params, dataset: 'breakdown', by: ['city', 'week'] }).then(() => toast.success('Results by city and week downloaded'), (e: Error) => toast.error(e.message))
  return (
    <div role="region" aria-label="Filters" className="flex items-center gap-2 border-t border-line px-4 py-2 sm:px-6">
      <div className="hidden min-w-0 flex-1 flex-wrap items-center gap-1.5 md:flex">{controls}</div>
      <Button size="sm" className="md:hidden" onClick={() => setSheet(true)}><SlidersHorizontal />Filters{count > 0 && ` (${count})`}</Button>
      <Dialog open={sheet} onOpenChange={setSheet} title="Filters"><div className="flex flex-wrap gap-2">{controls}</div><Button variant="primary" className="mt-6 w-full" onClick={() => setSheet(false)}>Show results</Button></Dialog>
      <div className="ml-auto flex shrink-0 items-center gap-0.5 self-start">
        {count > 0 && <Button size="sm" variant="ghost" onClick={reset}><RotateCcw />Reset</Button>}
        <Views options={options.data} />
        <Button size="sm" variant="ghost" onClick={() => void save()} aria-label="Export filtered results as CSV"><Download /><span className="max-xl:hidden">Export</span></Button>
      </div>
    </div>
  )
}
