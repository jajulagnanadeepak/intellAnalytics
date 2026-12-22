import { useQuery } from '@tanstack/react-query'
import { get } from './api'
import type { SavedView } from './types'

export const useSavedViews = (kind: SavedView['kind']) =>
  useQuery({ queryKey: ['views'], queryFn: () => get<SavedView[]>('/views'), select: (all) => all.filter((v) => v.kind === kind) })
