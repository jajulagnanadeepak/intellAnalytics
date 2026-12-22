import { create } from 'zustand'
import { createJSONStorage, persist } from 'zustand/middleware'
import type { Params } from '@/lib/api'
import type { Options } from '@/lib/types'

type Range = 'launch' | 'all' | 'custom'
export interface FilterValues {
  range: Range
  date_from: string | null
  date_to: string | null
  city: string[]
  store: string[]
  week: number[]
  period: 'night' | 'day' | null
  hour_from: number | null
  hour_to: number | null
  group: 'free_delivery' | 'control' | null
  cohort: number[]
}

export const DEFAULTS: FilterValues = {
  range: 'launch', date_from: null, date_to: null, city: [], store: [], week: [], period: null, hour_from: null, hour_to: null, group: null, cohort: [],
}

interface FilterState extends FilterValues {
  set: (patch: Partial<FilterValues>) => void
  replace: (values: Partial<FilterValues>) => void
  reset: () => void
}

/** Shared by all pages; kept for the browser session, so moving between pages or reloading keeps the selection. */
export const useFilters = create<FilterState>()(
  persist(
    (set) => ({
      ...DEFAULTS,
      // A store selection only makes sense inside the selected cities, so changing cities clears it.
      set: (patch) => set(patch.city && !patch.store ? { ...patch, store: [] } : patch),
      replace: (values) => set({ ...DEFAULTS, ...values }),
      reset: () => set(DEFAULTS),
    }),
    { name: 'zippto-filters', storage: createJSONStorage(() => sessionStorage) },
  ),
)

export const pick = (s: FilterValues): FilterValues => ({
  range: s.range, date_from: s.date_from, date_to: s.date_to, city: s.city, store: s.store, week: s.week, period: s.period, hour_from: s.hour_from, hour_to: s.hour_to, group: s.group, cohort: s.cohort,
})

/** Query parameters for the dashboard endpoints. */
export function toParams(f: FilterValues, options: Pick<Options, 'launch_date'>): Params {
  return {
    city: f.city, store: f.store, week: f.week, period: f.period, group: f.group, cohort: f.cohort, hour_from: f.hour_from, hour_to: f.hour_to,
    date_from: f.range === 'launch' ? options.launch_date : f.range === 'custom' ? f.date_from : null,
    date_to: f.range === 'custom' ? f.date_to : null,
  }
}

/** Load a saved view. The server stores plain API filters, so the date preset has to be recognised again. */
export function fromPayload(p: Record<string, unknown>, options: Pick<Options, 'launch_date'>): FilterValues {
  const known = Object.fromEntries(Object.entries(p).filter(([k]) => k in DEFAULTS)) as Partial<FilterValues>
  const range: Range = known.date_from === options.launch_date && !known.date_to ? 'launch' : known.date_from || known.date_to ? 'custom' : 'all'
  return { ...DEFAULTS, ...known, range, ...(range === 'custom' ? {} : { date_from: null, date_to: null }) }
}

export function activeCount(f: FilterValues): number {
  return [f.range !== 'launch', f.city.length, f.store.length, f.week.length, f.period, f.hour_from !== null || f.hour_to !== null, f.group, f.cohort.length].filter(Boolean).length
}
