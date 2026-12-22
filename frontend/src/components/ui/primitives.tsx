import * as D from '@radix-ui/react-dialog'
import * as P from '@radix-ui/react-popover'
import { Slot } from '@radix-ui/react-slot'
import * as T from '@radix-ui/react-tooltip'
import { cva, type VariantProps } from 'class-variance-authority'
import { X } from 'lucide-react'
import type { ComponentProps, ReactNode } from 'react'
import { cn } from '@/lib/utils'

const button = cva('inline-flex shrink-0 items-center justify-center gap-2 whitespace-nowrap rounded-lg font-medium transition-colors disabled:opacity-50 [&_svg]:size-4 [&_svg]:shrink-0', {
  variants: {
    variant: {
      primary: 'bg-brand text-brand-ink hover:opacity-90',
      outline: 'border border-line bg-surface hover:bg-raised',
      ghost: 'hover:bg-raised',
      danger: 'border border-bad/50 text-bad hover:bg-bad/10',
    },
    size: { md: 'h-9 px-3.5 text-sm', sm: 'h-8 px-2.5 text-xs', icon: 'size-9' },
  },
  defaultVariants: { variant: 'outline', size: 'md' },
})
export function Button({ className, variant, size, asChild, ...p }: ComponentProps<'button'> & VariantProps<typeof button> & { asChild?: boolean }) {
  const C = asChild ? Slot : 'button'
  return <C {...(asChild ? {} : { type: 'button' as const })} className={cn(button({ variant, size }), className)} {...p} />
}

export const Card = ({ className, ...p }: ComponentProps<'section'>) => <section className={cn('min-w-0 rounded-xl border border-line bg-surface shadow-sm', className)} {...p} />

const badge = cva('inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-xs font-medium [&_svg]:size-3', {
  variants: {
    tone: {
      neutral: 'border-line bg-raised text-muted',
      brand: 'border-brand/40 bg-brand/10 text-brand',
      good: 'border-good/40 bg-good/10 text-good',
      warn: 'border-warn/40 bg-warn/10 text-warn',
      bad: 'border-bad/40 bg-bad/10 text-bad',
    },
  },
  defaultVariants: { tone: 'neutral' },
})
export type Tone = NonNullable<VariantProps<typeof badge>['tone']>
export const Badge = ({ className, tone, ...p }: ComponentProps<'span'> & VariantProps<typeof badge>) => <span className={cn(badge({ tone }), className)} {...p} />

const field = 'h-9 w-full rounded-lg border border-line bg-surface px-3 text-sm placeholder:text-muted disabled:opacity-50'
export const Input = ({ className, ...p }: ComponentProps<'input'>) => <input className={cn(field, className)} {...p} />
export const Select = ({ className, ...p }: ComponentProps<'select'>) => <select className={cn(field, 'pr-8', className)} {...p} />
export const Field = ({ label, hint, children, className }: { label: string; hint?: string; children: ReactNode; className?: string }) => (
  <label className={cn('block space-y-1.5', className)}>
    <span className="text-xs font-medium text-muted">{label}</span>
    {children}
    {hint && <span className="block text-xs text-muted">{hint}</span>}
  </label>
)
export const Skeleton = ({ className }: { className?: string }) => <div aria-hidden className={cn('animate-pulse rounded-lg bg-raised', className)} />

export const TipProvider = T.Provider
export function Tip({ text, children }: { text: ReactNode; children: ReactNode }) {
  return (
    <T.Root>
      <T.Trigger asChild>{children}</T.Trigger>
      <T.Portal>
        <T.Content sideOffset={6} collisionPadding={8} className="z-50 max-w-72 rounded-lg border border-line bg-raised px-3 py-2 text-xs leading-relaxed shadow-lg">{text}</T.Content>
      </T.Portal>
    </T.Root>
  )
}

export function Popover({ trigger, children, className, align = 'start' }: { trigger: ReactNode; children: ReactNode; className?: string; align?: 'start' | 'end' }) {
  return (
    <P.Root>
      <P.Trigger asChild>{trigger}</P.Trigger>
      <P.Portal>
        <P.Content align={align} sideOffset={6} collisionPadding={8}
          className={cn('z-50 max-h-[min(24rem,var(--radix-popover-content-available-height))] w-64 overflow-y-auto rounded-xl border border-line bg-surface p-2 shadow-xl', className)}>
          {children}
        </P.Content>
      </P.Portal>
    </P.Root>
  )
}

export function Dialog({ open, onOpenChange, title, description, children, className, side }: {
  open: boolean; onOpenChange: (o: boolean) => void; title: string; description?: string; children: ReactNode; className?: string; side?: 'left' | 'right'
}) {
  return (
    <D.Root open={open} onOpenChange={onOpenChange}>
      <D.Portal>
        <D.Overlay className="fixed inset-0 z-40 bg-black/60" />
        <D.Content {...(description ? {} : { 'aria-describedby': undefined })}
          className={cn('fixed z-50 flex flex-col border border-line bg-surface shadow-2xl focus:outline-none',
            side ? cn('inset-y-0 w-[min(20rem,88vw)]', side === 'left' ? 'left-0 border-l-0' : 'right-0 border-r-0')
              : 'left-1/2 top-1/2 max-h-[88dvh] w-[min(46rem,94vw)] -translate-x-1/2 -translate-y-1/2 rounded-2xl', className)}>
          <header className="flex items-start justify-between gap-4 border-b border-line px-5 py-4">
            <div>
              <D.Title className="text-base font-semibold">{title}</D.Title>
              {description && <D.Description className="mt-0.5 text-sm text-muted">{description}</D.Description>}
            </div>
            <D.Close asChild><Button variant="ghost" size="icon" aria-label="Close" className="-mr-2 -mt-1"><X /></Button></D.Close>
          </header>
          <div className="min-h-0 flex-1 overflow-y-auto p-5">{children}</div>
        </D.Content>
      </D.Portal>
    </D.Root>
  )
}

/** A row of exclusive choices. */
export function Segmented<V extends string>({ value, onChange, options, label, className }: {
  value: V; onChange: (v: V) => void; options: readonly { value: V; label: string }[]; label: string; className?: string
}) {
  return (
    <div role="group" aria-label={label} className={cn('inline-flex max-w-full overflow-x-auto rounded-lg border border-line bg-raised p-0.5', className)}>
      {options.map((o) => (
        <button key={o.value} type="button" aria-pressed={value === o.value} onClick={() => onChange(o.value)}
          className={cn('h-7.5 whitespace-nowrap rounded-md px-3 text-xs font-medium text-muted transition-colors hover:text-ink', value === o.value && 'bg-surface text-ink shadow-sm')}>
          {o.label}
        </button>
      ))}
    </div>
  )
}
