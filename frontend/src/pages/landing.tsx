import { Bot, ChartNoAxesCombined, FlaskConical, Gauge, Menu, ShieldCheck, TrendingUp, Wallet, X } from 'lucide-react'
import { type ReactNode, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Brand, DayBand } from '@/components/brand'
import { Button } from '@/components/ui/primitives'
import { useMe } from '@/lib/session'
import { cn } from '@/lib/utils'

const GITHUB_URL = import.meta.env.VITE_GITHUB_URL as string | undefined
const SECTIONS = [['#product', 'Product'], ['#analytics', 'Analytics'], ['#features', 'Features'], ['#about', 'About']] as const

function useTitle(title: string) {
  useEffect(() => { document.title = title }, [title])
}

export function PublicHeader() {
  const me = useMe()
  const [open, setOpen] = useState(false)
  const signedIn = !!me.data
  const actions = signedIn
    ? <Button asChild variant="primary"><Link to="/app">Open dashboard</Link></Button>
    : <><Button asChild variant="ghost"><Link to="/login">Sign in</Link></Button><Button asChild variant="primary"><Link to="/register">Get started</Link></Button></>
  return (
    <header className="sticky top-0 z-40 border-b border-line/70 bg-bg/80 backdrop-blur">
      <div className="mx-auto flex h-16 max-w-6xl items-center gap-6 px-5">
        <Link to="/" aria-label="Zippto Intelligence, home"><Brand /></Link>
        <nav aria-label="Sections" className="hidden flex-1 md:block">
          <ul className="flex gap-1 text-sm">{SECTIONS.map(([href, label]) => <li key={href}><a href={`/${href}`} className="rounded-md px-3 py-2 text-muted hover:text-ink">{label}</a></li>)}</ul>
        </nav>
        <div className="ml-auto hidden items-center gap-2 md:flex">{actions}</div>
        <Button variant="ghost" size="icon" className="ml-auto md:hidden" aria-expanded={open} aria-controls="public-menu" aria-label={open ? 'Close menu' : 'Open menu'} onClick={() => setOpen(!open)}>{open ? <X /> : <Menu />}</Button>
      </div>
      {open && (
        <nav id="public-menu" aria-label="Sections" className="border-t border-line px-5 pb-5 md:hidden">
          <ul className="py-2">{SECTIONS.map(([href, label]) => <li key={href}><a href={`/${href}`} onClick={() => setOpen(false)} className="block py-2.5 text-sm">{label}</a></li>)}</ul>
          <div className="flex gap-2 [&>*]:flex-1">{actions}</div>
        </nav>
      )}
    </header>
  )
}

export function PublicFooter() {
  const col = (title: string, links: ReactNode) => (
    <div><h2 className="text-sm font-semibold">{title}</h2><ul className="mt-3 space-y-2 text-sm text-muted">{links}</ul></div>
  )
  const a = 'hover:text-ink'
  return (
    <footer className="border-t border-line">
      <div className="mx-auto grid max-w-6xl gap-10 px-5 py-12 sm:grid-cols-2 lg:grid-cols-[1.5fr_1fr_1fr_1fr]">
        <div className="max-w-xs">
          <Brand />
          <p className="mt-4 text-sm text-muted">Decision intelligence for night delivery: orders, margins, experiments and demand, from one cleaned dataset.</p>
        </div>
        {col('Product', <>{SECTIONS.slice(0, 3).map(([href, label]) => <li key={href}><a className={a} href={`/${href}`}>{label}</a></li>)}<li><Link className={a} to="/login">Sign in</Link></li></>)}
        {col('Documentation', <>
          <li><a className={a} href="/api/docs" target="_blank" rel="noreferrer">API reference</a></li>
          {GITHUB_URL && <li><a className={a} href={GITHUB_URL} target="_blank" rel="noreferrer">GitHub repository</a></li>}
          <li><Link className={a} to="/forgot-password">Password help</Link></li>
        </>)}
        {col('Company', <>
          <li><a className={a} href="/#about">About</a></li>
          <li><a className={a} href="/#contact">Contact</a></li>
          <li><Link className={a} to="/privacy">Privacy</Link></li>
          <li><Link className={a} to="/terms">Terms</Link></li>
        </>)}
      </div>
      <p className="mx-auto max-w-6xl px-5 pb-8 text-xs text-muted">Zippto Intelligence. Built on the Zippto Night Owl delivery dataset.</p>
    </footer>
  )
}

const FEATURES = [
  { icon: Gauge, title: 'Executive intelligence', text: 'Twelve headline measures, from delivered orders to on-time delivery. Each one opens its formula, its source table and the orders behind it.' },
  { icon: Wallet, title: 'Unit economics', text: 'A waterfall from GMV to contribution margin per order, split by night and day, with the store cost that the margin has to carry.' },
  { icon: FlaskConical, title: 'Experimentation analytics', text: 'Validity checks first, then effects with confidence intervals and corrected p-values. Inconclusive results are labelled as inconclusive.' },
  { icon: Bot, title: 'AI data assistant', text: 'Known questions get verified calculations. With a language model connected, it writes read-only SQL that is checked before it runs, and shows it.' },
  { icon: TrendingUp, title: 'Demand forecasting', text: 'Night orders per city for the next four weeks, with 95% intervals. The model is chosen by its error on days it had not seen.' },
  { icon: ShieldCheck, title: 'Data quality monitoring', text: 'Every pipeline run records rejected rows, rule checks and a quality score. Rejected rows are kept for review, never silently dropped.' },
]

const QUESTIONS = [
  { q: 'Do night deliveries make money?', a: 'Margin per night order against a day order, after rider, packaging and store costs.', where: 'Night vs Day, Unit Economics' },
  { q: 'Which cities lose money at night?', a: 'A city and store ranking by contribution margin, with a drill-down to single orders.', where: 'City Performance' },
  { q: 'Did free delivery work?', a: 'Treatment against control on orders, conversion and margin, week by week, so a novelty effect shows up.', where: 'Experimentation Studio' },
  { q: 'How many night orders should we plan for?', a: 'A four-week forecast per city with intervals wide enough to be honest.', where: 'Demand Forecasting' },
  { q: 'Which cost should we move first?', a: 'Change rider pay, fees or store hours and compare up to six scenarios with their break-even points.', where: 'Scenario Simulator' },
]

const PIPELINE = [
  ['Ingest', 'The raw order export is loaded and every row is checked against its schema.'],
  ['Clean', 'Duplicates, impossible values and broken timestamps are fixed or quarantined, with a reason.'],
  ['Model', 'Tested SQL models build one warehouse of orders, customers, stores and experiment groups.'],
  ['Decide', 'Dashboards, statistical tests, forecasts and a CFO memo all read the same numbers.'],
]

export function Landing() {
  useTitle('Zippto Intelligence: delivery analytics for profitable decisions')
  return (
    <div className="min-h-dvh">
      <a href="#top" className="sr-only z-50 rounded-lg bg-brand px-3 py-2 text-brand-ink focus:not-sr-only focus:fixed focus:left-3 focus:top-3">Skip to content</a>
      <PublicHeader />
      <main id="top">
        <section className="glow-top" aria-labelledby="hero">
          <div className="mx-auto max-w-6xl px-5 pb-16 pt-16 sm:pt-24">
            <div className="max-w-3xl">
              <h1 id="hero" className="text-4xl font-semibold leading-[1.05] tracking-[-0.035em] sm:text-6xl">Turn Delivery Data Into Profitable Decisions.</h1>
              <p className="mt-6 max-w-2xl text-lg leading-relaxed text-muted">An intelligent analytics platform helping delivery businesses understand demand, optimize unit economics and make evidence-backed growth decisions.</p>
              <div className="mt-8 flex flex-wrap gap-3">
                <Button asChild variant="primary" className="h-11 px-5 text-sm"><Link to="/register">Get started</Link></Button>
                <Button asChild className="h-11 px-5 text-sm"><a href="#product">Explore platform</a></Button>
              </div>
            </div>
            <DayBand className="mt-14 max-w-3xl" />
            <p className="mt-3 max-w-xl text-sm text-muted">Four hours of the day decide whether night delivery pays. Every chart in the platform can separate them from the other twenty.</p>
            <figure className="mt-12 overflow-hidden rounded-2xl border border-line bg-surface shadow-[0_30px_80px_-30px_var(--glow)]">
              <div className="flex items-center gap-1.5 border-b border-line px-4 py-2.5" aria-hidden>
                <span className="size-2.5 rounded-full bg-line" /><span className="size-2.5 rounded-full bg-line" /><span className="size-2.5 rounded-full bg-line" />
                <span className="ml-3 truncate text-xs text-muted">Executive Overview</span>
              </div>
              <img src="/preview-overview.png" width={1440} height={900} alt="The executive overview: KPI cards, orders and margin trends by week, and a city ranking" className="block w-full" />
              <figcaption className="sr-only">Screenshot of the executive dashboard, taken from the running application.</figcaption>
            </figure>
          </div>
        </section>

        <section id="product" className="scroll-mt-16 border-t border-line" aria-labelledby="product-h">
          <div className="mx-auto max-w-6xl px-5 py-20">
            <h2 id="product-h" className="max-w-2xl text-3xl font-semibold tracking-tight">From a messy export to a decision, in one pipeline</h2>
            <p className="mt-3 max-w-2xl text-muted">Each step leaves a record you can open, so a number on the dashboard can be traced back to the rows it came from.</p>
            <ol className="mt-12 grid gap-px overflow-hidden rounded-2xl border border-line bg-line sm:grid-cols-2 lg:grid-cols-4">
              {PIPELINE.map(([t, d], i) => (
                <li key={t} className="bg-surface p-6">
                  <span className="grid size-8 place-items-center rounded-full border border-brand/40 text-sm font-semibold text-brand tabular">{i + 1}</span>
                  <h3 className="mt-5 font-semibold">{t}</h3>
                  <p className="mt-2 text-sm text-muted">{d}</p>
                </li>
              ))}
            </ol>
          </div>
        </section>

        <section id="features" className="scroll-mt-16 border-t border-line" aria-labelledby="features-h">
          <div className="mx-auto max-w-6xl px-5 py-20">
            <h2 id="features-h" className="max-w-2xl text-3xl font-semibold tracking-tight">What is inside</h2>
            <ul className="mt-12 grid gap-x-12 sm:grid-cols-2 lg:grid-cols-3">
              {FEATURES.map(({ icon: Icon, title, text }) => (
                <li key={title} className="border-t border-line py-7">
                  <Icon className="size-5 text-brand" aria-hidden />
                  <h3 className="mt-4 font-semibold">{title}</h3>
                  <p className="mt-2 text-sm leading-relaxed text-muted">{text}</p>
                </li>
              ))}
            </ul>
          </div>
        </section>

        <section id="analytics" className="scroll-mt-16 border-t border-line bg-surface" aria-labelledby="analytics-h">
          <div className="mx-auto grid max-w-6xl gap-12 px-5 py-20 lg:grid-cols-[1fr_1.6fr]">
            <div>
              <ChartNoAxesCombined className="size-6 text-accent" aria-hidden />
              <h2 id="analytics-h" className="mt-4 text-3xl font-semibold tracking-tight">Questions it answers</h2>
              <p className="mt-3 text-muted">Built around the decisions a delivery business has to make about its night service, not around a list of charts.</p>
            </div>
            <dl className="divide-y divide-line">
              {QUESTIONS.map(({ q, a, where }) => (
                <div key={q} className="grid gap-1 py-5 sm:grid-cols-[1fr_auto] sm:gap-6">
                  <dt className="font-semibold">{q}</dt>
                  <dd className="text-xs text-accent sm:row-span-2 sm:text-right">{where}</dd>
                  <dd className="text-sm text-muted">{a}</dd>
                </div>
              ))}
            </dl>
          </div>
        </section>

        <section id="about" className="scroll-mt-16 border-t border-line" aria-labelledby="about-h">
          <div className="mx-auto grid max-w-6xl gap-10 px-5 py-20 md:grid-cols-2">
            <div>
              <h2 id="about-h" className="text-3xl font-semibold tracking-tight">About</h2>
              <p className="mt-4 text-muted">Zippto Intelligence is a decision intelligence platform built on the Zippto Night Owl dataset: eight weeks of night delivery across 16 stores, with a randomised free-delivery experiment running alongside it.</p>
              <p className="mt-3 text-muted">Every figure comes from the cleaned data. Where the evidence is too thin to decide, the platform says so.</p>
            </div>
            <div id="contact" className="scroll-mt-16 rounded-2xl border border-line p-6">
              <h2 className="text-lg font-semibold">Contact</h2>
              <p className="mt-2 text-sm text-muted">For access, roles or a password reset, contact the administrator of your workspace. New accounts can be created from the sign-up page and start with access to the executive overview.</p>
              <div className="mt-5 flex flex-wrap gap-2">
                <Button asChild variant="primary"><Link to="/register">Create an account</Link></Button>
                <Button asChild><Link to="/login">Sign in</Link></Button>
              </div>
            </div>
          </div>
        </section>
      </main>
      <PublicFooter />
    </div>
  )
}

function LegalPage({ title, children }: { title: string; children: ReactNode }) {
  useTitle(`${title} · Zippto Intelligence`)
  return (
    <div className="flex min-h-dvh flex-col">
      <PublicHeader />
      <main className="mx-auto w-full max-w-2xl flex-1 px-5 py-16">
        <h1 className="text-3xl font-semibold tracking-tight">{title}</h1>
        <div className={cn('mt-8 space-y-6 text-sm leading-relaxed text-muted', '[&_h2]:text-base [&_h2]:font-semibold [&_h2]:text-ink')}>{children}</div>
      </main>
      <PublicFooter />
    </div>
  )
}

export const Terms = () => (
  <LegalPage title="Terms of use">
    <p>These terms describe how this installation of Zippto Intelligence may be used. The operator of the installation may replace them with their own.</p>
    <section><h2>Your account</h2><p className="mt-2">Keep your password to yourself. You are responsible for what is done with your account. An administrator can change your role or remove your access.</p></section>
    <section><h2>Acceptable use</h2><p className="mt-2">Use the platform to analyse the data you have been given access to. Do not try to reach data outside your role, to overload the service, or to get around its security checks.</p></section>
    <section><h2>The numbers</h2><p className="mt-2">Analyses are calculated from the dataset loaded into this installation and are only as good as that data. Forecasts and scenarios are estimates, shown with their uncertainty, not promises.</p></section>
  </LegalPage>
)

export const Privacy = () => (
  <LegalPage title="Privacy notice">
    <p>What this installation stores about you, and why.</p>
    <section><h2>Account details</h2><p className="mt-2">Your name, email address and role. Your password is stored only as an Argon2 hash; nobody, including administrators, can read it.</p></section>
    <section><h2>Sessions</h2><p className="mt-2">When you sign in, the browser receives one HttpOnly cookie that holds your session. It is not readable by scripts and is not used for tracking. Without "Remember me" it is removed when the browser closes.</p></section>
    <section><h2>Activity log</h2><p className="mt-2">Sign-ins, SQL queries, assistant questions, report downloads and pipeline runs are recorded with your account and the time, so administrators can audit access to the data.</p></section>
    <section><h2>Language model</h2><p className="mt-2">If an administrator connects a language model, your question to the assistant, the table and column names, and up to 50 result rows are sent to that provider. Customer and order identifiers are never sent.</p></section>
  </LegalPage>
)
