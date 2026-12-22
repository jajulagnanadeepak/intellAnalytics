import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Check, Eye, EyeOff, Loader2, ShieldCheck } from 'lucide-react'
import { type ComponentProps, type FormEvent, type ReactNode, useEffect, useId, useState } from 'react'
import { Link, Navigate, useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import { Brand, DayBand } from '@/components/brand'
import { Button } from '@/components/ui/primitives'
import { ApiError, get, send } from '@/lib/api'
import { EXPIRED_KEY, useMe } from '@/lib/session'
import type { User } from '@/lib/types'
import { cn } from '@/lib/utils'

interface AuthConfig { registration_open: boolean; min_password_length: number; session_hours: number; password_reset: 'administrator' }
const useAuthConfig = () => useQuery({ queryKey: ['auth-config'], queryFn: () => get<AuthConfig>('/auth/config'), staleTime: Infinity, retry: false })

/** Words a person can act on. The server's own messages are written for users; anything else is replaced. */
export function authMessage(error: unknown): string {
  if (!(error instanceof ApiError)) return 'Something went wrong. Try again.'
  if (error.status === 0) return error.message
  if ([401, 403, 409, 429, 503].includes(error.status)) return error.message
  if (error.status === 422) return 'Check the highlighted fields and try again.'
  return 'Something went wrong on our side. Try again in a minute.'
}

/** Only paths inside the application; never an address on another site. */
const safeNext = (next: string | null) => (next && next.startsWith('/app') && !next.startsWith('//') ? next : '/app')

// ---------------------------------------------------------------------- layout
function AuthLayout({ title, intro, children, footer }: { title: string; intro: ReactNode; children: ReactNode; footer?: ReactNode }) {
  useEffect(() => { document.title = `${title} · Zippto Intelligence` }, [title])
  return (
    <div className="grid min-h-dvh lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
      <main className="flex flex-col px-5 py-6 sm:px-10">
        <Link to="/" aria-label="Zippto Intelligence, home" className="w-fit"><Brand /></Link>
        <div className="mx-auto flex w-full max-w-sm flex-1 flex-col justify-center py-10">
          <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
          <p className="mt-1.5 text-sm text-muted">{intro}</p>
          <div className="mt-7">{children}</div>
          {footer && <p className="mt-8 text-sm text-muted">{footer}</p>}
        </div>
        <p className="text-xs text-muted"><Link to="/terms" className="hover:text-ink">Terms</Link><span className="mx-2">/</span><Link to="/privacy" className="hover:text-ink">Privacy</Link></p>
      </main>
      <aside className="dark glow-top relative hidden overflow-hidden bg-bg text-ink lg:flex lg:flex-col lg:justify-between lg:p-12" aria-label="About Zippto Intelligence">
        <div className="absolute inset-0 -z-0 opacity-40 [background-image:linear-gradient(var(--line)_1px,transparent_1px),linear-gradient(90deg,var(--line)_1px,transparent_1px)] [background-size:48px_48px] [mask-image:radial-gradient(ellipse_at_top,black_30%,transparent_75%)]" aria-hidden />
        <div className="relative max-w-md">
          <p className="text-3xl font-semibold leading-tight tracking-tight">Every night order, from the first tap to the margin it leaves behind.</p>
          <p className="mt-4 text-muted">Delivered orders, unit economics, the free-delivery experiment and a four-week forecast, calculated from one cleaned dataset.</p>
        </div>
        <div className="relative">
          <DayBand />
          <ul className="mt-8 space-y-2.5 text-sm text-muted">
            {['Passwords stored only as Argon2 hashes', 'Sessions in an HttpOnly cookie that scripts cannot read', 'What you can open depends on your role, checked on the server'].map((t) => (
              <li key={t} className="flex gap-2.5"><ShieldCheck className="mt-0.5 size-4 shrink-0 text-accent" aria-hidden />{t}</li>
            ))}
          </ul>
        </div>
      </aside>
    </div>
  )
}

// ---------------------------------------------------------------------- fields
function TextField({ label, error, hint, ...input }: { label: string; error?: string; hint?: ReactNode } & ComponentProps<'input'>) {
  const id = useId()
  return (
    <div className="space-y-1.5">
      <label htmlFor={id} className="block text-sm font-medium">{label}</label>
      <input id={id} aria-invalid={!!error} aria-describedby={error ? `${id}-e` : hint ? `${id}-h` : undefined}
        className={cn('h-11 w-full rounded-lg border border-line bg-surface px-3.5 text-sm transition-colors placeholder:text-muted/70 hover:border-muted/60 focus-visible:border-brand', error && 'border-bad')} {...input} />
      {error ? <p id={`${id}-e`} className="text-xs text-bad">{error}</p> : hint ? <div id={`${id}-h`} className="text-xs text-muted">{hint}</div> : null}
    </div>
  )
}

function PasswordField({ label, error, hint, ...input }: { label: string; error?: string; hint?: ReactNode } & ComponentProps<'input'>) {
  const id = useId()
  const [shown, setShown] = useState(false)
  return (
    <div className="space-y-1.5">
      <label htmlFor={id} className="block text-sm font-medium">{label}</label>
      <div className="relative">
        <input id={id} type={shown ? 'text' : 'password'} aria-invalid={!!error} aria-describedby={error ? `${id}-e` : hint ? `${id}-h` : undefined}
          className={cn('h-11 w-full rounded-lg border border-line bg-surface pl-3.5 pr-11 text-sm transition-colors hover:border-muted/60 focus-visible:border-brand', error && 'border-bad')} {...input} />
        <button type="button" onClick={() => setShown(!shown)} aria-label={shown ? `Hide ${label.toLowerCase()}` : `Show ${label.toLowerCase()}`} aria-pressed={shown}
          className="absolute inset-y-0 right-0 grid w-11 place-items-center text-muted hover:text-ink">
          {shown ? <EyeOff className="size-4" aria-hidden /> : <Eye className="size-4" aria-hidden />}
        </button>
      </div>
      {error ? <p id={`${id}-e`} className="text-xs text-bad">{error}</p> : hint ? <div id={`${id}-h`} className="text-xs text-muted">{hint}</div> : null}
    </div>
  )
}

/** A rough guide, not a rule: the server only requires the minimum length. */
export function passwordStrength(p: string, min = 12): { score: 0 | 1 | 2 | 3 | 4; label: string } {
  if (!p) return { score: 0, label: '' }
  if (p.length < min) return { score: 1, label: `Too short: ${min - p.length} more characters` }
  const kinds = [/[a-z]/, /[A-Z]/, /\d/, /[^A-Za-z0-9]/].filter((r) => r.test(p)).length
  const score = Math.min(4, 1 + (p.length >= 16 ? 1 : 0) + (kinds >= 3 ? 1 : 0) + (kinds === 4 || p.length >= 20 ? 1 : 0)) as 1 | 2 | 3 | 4
  return { score, label: ['', 'Weak', 'Fair', 'Good', 'Strong'][score]! }
}

function Strength({ password, min }: { password: string; min: number }) {
  const { score, label } = passwordStrength(password, min)
  const tone = score <= 1 ? 'bg-bad' : score === 2 ? 'bg-warn' : 'bg-good'
  return (
    <div aria-live="polite">
      <div className="mt-2 grid grid-cols-4 gap-1" aria-hidden>{[1, 2, 3, 4].map((i) => <span key={i} className={cn('h-1 rounded-full bg-raised', i <= score && tone)} />)}</div>
      <p className="mt-1.5">{label ? `Password strength: ${label}` : `At least ${min} characters. A short sentence is easy to remember and hard to guess.`}</p>
    </div>
  )
}

const Submit = ({ busy, children, busyText }: { busy: boolean; children: ReactNode; busyText: string }) => (
  <Button type="submit" variant="primary" className="h-11 w-full text-sm" disabled={busy} aria-busy={busy}>
    {busy ? <><Loader2 className="animate-spin" aria-hidden />{busyText}</> : children}
  </Button>
)

const FormAlert = ({ text, tone = 'bad' }: { text: string; tone?: 'bad' | 'brand' }) => (
  <p role={tone === 'bad' ? 'alert' : 'status'} className={cn('rounded-lg border px-3 py-2.5 text-sm', tone === 'bad' ? 'border-bad/40 bg-bad/10 text-bad' : 'border-brand/40 bg-brand/10 text-ink')}>{text}</p>
)

/** Signed-in people go straight to the application. */
function PublicOnly({ children }: { children: ReactNode }) {
  const me = useMe()
  const [params] = useSearchParams()
  if (me.data) return <Navigate to={safeNext(params.get('next'))} replace />
  if (me.data === undefined && me.isPending) return <div className="grid min-h-dvh place-items-center" role="status" aria-label="Loading"><Loader2 className="size-6 animate-spin text-muted" aria-hidden /></div>
  return children
}

// ---------------------------------------------------------------------- pages
function LoginForm() {
  const client = useQueryClient()
  const navigate = useNavigate()
  const location = useLocation()
  const [params] = useSearchParams()
  const config = useAuthConfig()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [notice] = useState(() => {
    const expired = sessionStorage.getItem(EXPIRED_KEY)
    sessionStorage.removeItem(EXPIRED_KEY)
    if (expired) return 'Your session has ended. Sign in again to continue.'
    return (location.state as { notice?: string } | null)?.notice ?? ''
  })
  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    const form = new FormData(e.currentTarget)
    setBusy(true)
    setError('')
    try {
      const user = await send<User>('POST', '/auth/login', { email: form.get('email'), password: form.get('password'), remember: form.get('remember') === 'on' })
      client.setQueryData(['me'], user)
      navigate(safeNext(params.get('next')), { replace: true })
    } catch (err) {
      setError(authMessage(err))
      setBusy(false)
    }
  }
  return (
    <AuthLayout title="Sign in" intro="Welcome back. Your role decides which pages you see."
      footer={config.data?.registration_open !== false && <>New to Zippto Intelligence? <Link to="/register" className="font-medium text-brand hover:underline">Create an account</Link></>}>
      <form onSubmit={(e) => void submit(e)} className="space-y-4" noValidate={false}>
        {notice && !error && <FormAlert text={notice} tone="brand" />}
        <TextField label="Email" name="email" type="email" autoComplete="username" required autoFocus placeholder="you@company.com" />
        <PasswordField label="Password" name="password" autoComplete="current-password" required />
        <div className="flex items-center justify-between gap-3 text-sm">
          <label className="flex items-center gap-2"><input type="checkbox" name="remember" defaultChecked className="size-4 accent-[var(--brand)]" />Remember me</label>
          <Link to="/forgot-password" className="font-medium text-brand hover:underline">Forgot password?</Link>
        </div>
        {error && <FormAlert text={error} />}
        <Submit busy={busy} busyText="Signing in">Sign in</Submit>
      </form>
    </AuthLayout>
  )
}

function RegisterForm() {
  const client = useQueryClient()
  const navigate = useNavigate()
  const config = useAuthConfig()
  const min = config.data?.min_password_length ?? 12
  const [password, setPassword] = useState('')
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  if (config.data && !config.data.registration_open) {
    return (
      <AuthLayout title="Sign-up is closed" intro="Accounts for this workspace are created by an administrator."
        footer={<>Already have an account? <Link to="/login" className="font-medium text-brand hover:underline">Sign in</Link></>}>
        <FormAlert tone="brand" text="Ask your administrator to create an account for you. They can choose the role that fits your work." />
      </AuthLayout>
    )
  }
  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    const f = new FormData(e.currentTarget)
    const v = { full_name: String(f.get('full_name') ?? '').trim(), email: String(f.get('email') ?? '').trim(), password: String(f.get('password') ?? ''), confirm: String(f.get('confirm') ?? ''), accept_terms: f.get('terms') === 'on' }
    const found: Record<string, string> = {}
    if (!v.full_name) found.full_name = 'Enter your name.'
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(v.email)) found.email = 'Enter an email address like name@company.com.'
    if (v.password.length < min) found.password = `Use at least ${min} characters.`
    if (v.confirm !== v.password) found.confirm = 'The passwords do not match.'
    if (!v.accept_terms) found.terms = 'Accept the terms to create an account.'
    setErrors(found)
    setError('')
    if (Object.keys(found).length) return
    setBusy(true)
    try {
      const user = await send<User>('POST', '/auth/register', { full_name: v.full_name, email: v.email, password: v.password, accept_terms: v.accept_terms })
      client.setQueryData(['me'], user)
      navigate('/app', { replace: true })
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) setErrors({ email: 'An account with this email already exists. Sign in instead.' })
      else setError(authMessage(err))
      setBusy(false)
    }
  }
  return (
    <AuthLayout title="Create your account" intro="New accounts can open the executive overview. An administrator can give you access to more."
      footer={<>Already have an account? <Link to="/login" className="font-medium text-brand hover:underline">Sign in</Link></>}>
      <form onSubmit={(e) => void submit(e)} className="space-y-4" noValidate>
        <TextField label="Full name" name="full_name" autoComplete="name" maxLength={120} required autoFocus error={errors.full_name} />
        <TextField label="Work email" name="email" type="email" autoComplete="email" maxLength={254} required placeholder="you@company.com" error={errors.email} />
        <PasswordField label="Password" name="password" autoComplete="new-password" maxLength={128} required value={password} onChange={(e) => setPassword(e.target.value)}
          error={errors.password} hint={<Strength password={password} min={min} />} />
        <PasswordField label="Confirm password" name="confirm" autoComplete="new-password" maxLength={128} required error={errors.confirm} />
        <div>
          <label className="flex items-start gap-2.5 text-sm">
            <input type="checkbox" name="terms" className="mt-0.5 size-4 accent-[var(--brand)]" aria-invalid={!!errors.terms} />
            <span>I accept the <Link to="/terms" target="_blank" className="font-medium text-brand hover:underline">terms of use</Link> and the <Link to="/privacy" target="_blank" className="font-medium text-brand hover:underline">privacy notice</Link>.</span>
          </label>
          {errors.terms && <p className="mt-1.5 text-xs text-bad">{errors.terms}</p>}
        </div>
        {error && <FormAlert text={error} />}
        <Submit busy={busy} busyText="Creating account">Create account</Submit>
      </form>
    </AuthLayout>
  )
}

function ForgotPassword() {
  return (
    <AuthLayout title="Reset your password" intro="Password resets are handled by your workspace administrator."
      footer={<Link to="/login" className="font-medium text-brand hover:underline">Back to sign in</Link>}>
      <div className="space-y-4 text-sm">
        <FormAlert tone="brand" text="This workspace does not send reset emails. Ask your administrator to set a new password for you." />
        <ol className="space-y-3">
          {['Contact your administrator and say which email you sign in with.', 'They set a temporary password and send it to you in a private channel.', 'Sign in, then choose your own password under Settings. Your other sessions end at that moment.'].map((t) => (
            <li key={t} className="flex gap-3"><Check className="mt-0.5 size-4 shrink-0 text-accent" aria-hidden />{t}</li>
          ))}
        </ol>
        <details className="rounded-lg border border-line p-3 text-muted">
          <summary className="font-medium text-ink">For administrators</summary>
          <p className="mt-2">On the server, run <code className="rounded bg-raised px-1.5 py-0.5 font-mono text-xs text-ink">python -m app.cli reset-password --email name@company.com</code>. The command asks for the new password without showing it.</p>
        </details>
      </div>
    </AuthLayout>
  )
}

export const LoginPage = () => <PublicOnly><LoginForm /></PublicOnly>
export const RegisterPage = () => <PublicOnly><RegisterForm /></PublicOnly>
export const ForgotPasswordPage = () => <ForgotPassword />
