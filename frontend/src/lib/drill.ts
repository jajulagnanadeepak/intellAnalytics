import { useNavigate } from 'react-router-dom'
import { useFilters } from '@/stores/filters'

/** Drill-down sets the shared filters, so every panel follows and the step can be undone in the filter bar. */
export function useDrill() {
  const set = useFilters((s) => s.set)
  const navigate = useNavigate()
  return {
    city: (c: string) => set({ city: [c] }),
    store: (s: string) => set({ store: [s] }),
    week: (w: number) => set({ week: [w] }),
    hour: (h: number) => {
      set({ hour_from: h, hour_to: h })
      navigate('/app/orders')
    },
  }
}
