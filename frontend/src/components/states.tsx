import type { UseQueryResult } from '@tanstack/react-query'
import { AlertTriangle, Inbox, Lock, RotateCw } from 'lucide-react'
import { type ReactNode, useEffect, useState } from 'react'
import { ApiError } from '@/lib/api'
import { cn } from '@/lib/utils'
import { Button, Skeleton } from './ui/primitives'

export function ErrorState({ error, onRetry, className }: { error: unknown; onRetry?: () => void; className?: string }) {
  const forbidden = error instanceof ApiError && error.status === 403
  const Icon = forbidden ? Lock : AlertTriangle
  return (
    <div role="alert" className={cn('flex flex-col items-center justify-center gap-3 px-4 py-10 text-center', className)}>
      <Icon className={cn('size-6', forbidden ? 'text-muted' : 'text-bad')} aria-hidden />
      <p className="max-w-md text-sm">{error instanceof Error ? error.message : 'Something went wrong.'}</p>
      {onRetry && !forbidden && <Button size="sm" onClick={onRetry}><RotateCw />Try again</Button>}
    </div>
  )
}

export const EmptyState = ({ title = 'No orders match these filters', hint, action, className }: { title?: string; hint?: string; action?: ReactNode; className?: string }) => (
  <div className={cn('flex flex-col items-center justify-center gap-2 px-4 py-10 text-center', className)}>
    <Inbox className="size-6 text-muted" aria-hidden />
    <p className="text-sm font-medium">{title}</p>
    {hint && <p className="max-w-md text-sm text-muted">{hint}</p>}
    {action}
  </div>
)

/** Some first-time calculations take several seconds; say so instead of leaving a silent placeholder. */
export function Loading({ className }: { className?: string }) {
  const [slow, setSlow] = useState(false)
  useEffect(() => {
    const t = setTimeout(() => setSlow(true), 4000)
    return () => clearTimeout(t)
  }, [])
  return (
    <div role="status" aria-label="Loading" className={cn('relative h-64', className)}>
      <Skeleton className="h-full w-full" />
      {slow && <p className="absolute inset-0 grid place-items-center px-4 text-center text-sm text-muted">Still calculating. The first run after new data can take half a minute.</p>}
    </div>
  )
}

/** Loading, error, empty or content: the same rules on every panel. */
export function Await<T>({ query, children, empty, className }: { query: UseQueryResult<T>; children: (data: T) => ReactNode; empty?: (data: T) => boolean; className?: string }) {
  if (query.isError) return <ErrorState error={query.error} onRetry={() => void query.refetch()} className={className} />
  if (query.data === undefined) return <Loading className={className} />
  if (empty?.(query.data)) return <EmptyState className={className} />
  return <div className={cn('transition-opacity', query.isPlaceholderData && 'opacity-60')} aria-busy={query.isPlaceholderData}>{children(query.data)}</div>
}
