import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useShallow } from 'zustand/react/shallow'
import { pick, toParams, useFilters } from '@/stores/filters'
import { getData, type Params } from './api'
import type { Breakdown, Dimension, HeatmapData, KpiResponse, Options, OrdersPage } from './types'

/** An analytics result that does not depend on the filters. */
export const useAnalysis = <T>(path: string, params?: Params, enabled = true) =>
  useQuery({ queryKey: ['analysis', path, params ?? {}], queryFn: ({ signal }) => getData<T>(path, params, signal), enabled })

export const useOptions = () => useQuery({ queryKey: ['options'], queryFn: () => getData<Options>('/dashboard/options'), staleTime: Infinity })

/** Current filters as API parameters; null until the filter options (launch date) are known. */
export function useFilterParams(override: Params = {}): Params | null {
  const f = useFilters(useShallow(pick))
  const { data } = useOptions()
  return data ? { ...toParams(f, data), ...override } : null
}

function useFiltered<T>(path: string, extra: Params, override?: Params, enabled = true) {
  const filters = useFilterParams(override)
  const params = { ...filters, ...extra }
  return useQuery({
    queryKey: ['dashboard', path, params],
    queryFn: ({ signal }) => getData<T>(path, params, signal),
    enabled: enabled && filters !== null,
    placeholderData: keepPreviousData, // charts stay in place while a filter change loads
  })
}

export const useKpis = (override?: Params) => useFiltered<KpiResponse>('/dashboard/kpis', {}, override)
export const useBreakdown = (by: Dimension[], override?: Params, enabled = true) => useFiltered<Breakdown>('/dashboard/breakdown', { by }, override, enabled)
export const useHeatmap = (rows: 'city' | 'store', columns: 'week' | 'hour', metric: string, override?: Params, enabled = true) =>
  useFiltered<HeatmapData>('/dashboard/heatmap', { rows, columns, metric }, override, enabled)
export const useOrders = (page: { limit: number; offset: number; sort: string; descending: boolean }, override?: Params) => useFiltered<OrdersPage>('/dashboard/orders', page, override)
