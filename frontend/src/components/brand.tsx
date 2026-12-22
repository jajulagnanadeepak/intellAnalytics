import { cn } from '@/lib/utils'

export const Brand = ({ small, className }: { small?: boolean; className?: string }) => (
  <span className={cn('flex items-center gap-2.5 font-semibold', className)}>
    <img src="/favicon.svg" alt="" className="size-8" />
    {!small && <span className="leading-tight">Zippto<span className="block text-xs font-medium text-muted">Intelligence</span></span>}
  </span>
)

/**
 * The 24 hours of a delivery day, with the night window (00:00 to 04:00 IST, the definition used in every
 * calculation) lit in cyan. An illustration of the time window only: it carries no data values.
 */
export function DayBand({ className, labels = true }: { className?: string; labels?: boolean }) {
  return (
    <figure className={cn('select-none', className)} aria-label="The delivery day: night orders are those placed from 00:00 to 04:00 IST">
      <div className="grid grid-cols-24 items-end gap-[3px]" aria-hidden>
        {Array.from({ length: 24 }, (_, h) => (
          <span key={h}
            className={cn('block h-10 rounded-[3px] sm:h-12', h < 4 ? 'bg-accent shadow-[0_0_18px_-2px_var(--accent)]' : 'bg-brand/25')}
            style={h < 4 ? undefined : { opacity: 0.35 + 0.65 * Math.sin((Math.PI * (h - 4)) / 20) }} />
        ))}
      </div>
      {labels && (
        <figcaption className="mt-2 grid grid-cols-24 text-[11px] text-muted" aria-hidden>
          <span className="col-span-4 text-accent">00:00 night</span>
          <span className="col-span-8">04:00</span>
          <span className="col-span-6">12:00</span>
          <span className="col-span-6 text-right">24:00</span>
        </figcaption>
      )}
    </figure>
  )
}
