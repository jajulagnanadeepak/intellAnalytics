import { useMutation } from '@tanstack/react-query'
import { BadgeCheck, Bot, MessageSquarePlus, Send, Sparkles, TriangleAlert } from 'lucide-react'
import { type FormEvent, useEffect, useRef, useState } from 'react'
import { PageHeader } from '@/components/panel'
import { ResultTable, SqlCode } from '@/components/sql'
import { Badge, Button, Card, Input } from '@/components/ui/primitives'
import { send } from '@/lib/api'
import { useAnalysis } from '@/lib/queries'
import { useUser } from '@/lib/session'
import type { AssistantAnswer } from '@/lib/types'

interface Turn { id: number; question: string; answer?: AssistantAnswer; error?: string }
interface Status { language_model: boolean; provider: string | null; model: string | null; suggestions: string[] }

const List = ({ title, items }: { title: string; items: string[] }) => items.length === 0 ? null : (
  <div><h3 className="text-xs font-medium text-muted">{title}</h3><ul className="mt-1 list-disc space-y-1 pl-5">{items.map((t) => <li key={t}>{t}</li>)}</ul></div>
)

export function Answer({ a, onAsk }: { a: AssistantAnswer; onAsk: (q: string) => void }) {
  return (
    <div className="space-y-4 text-sm">
      {a.status === 'answered' && (a.engine === 'verified'
        ? <Badge tone="good"><BadgeCheck aria-hidden />Verified calculation</Badge>
        : <Badge tone="warn"><Sparkles aria-hidden />Written by a language model, SQL checked</Badge>)}
      <p className="text-base">{a.answer}</p>
      <List title="What the data shows" items={a.facts} />
      <List title={a.engine === 'language_model' ? 'Interpretation by the model' : 'Interpretation'} items={a.interpretation} />
      <List title="How it was calculated" items={a.calculation} />
      {a.warnings.map((w) => <p key={w} className="flex gap-2 rounded-lg border border-warn/40 bg-warn/10 px-3 py-2"><TriangleAlert className="mt-0.5 size-4 shrink-0 text-warn" aria-hidden />{w}</p>)}
      {a.evidence.map((e) => (
        <details key={e.title} className="rounded-lg border border-line">
          <summary className="px-3 py-2 font-medium">SQL and data: {e.title}</summary>
          <div className="space-y-3 border-t border-line p-3"><SqlCode sql={e.sql} /><ResultTable columns={e.columns} rows={e.rows} truncated={e.truncated} name="assistant_result" /></div>
        </details>
      ))}
      {a.citations.length > 0 && <div className="text-xs text-muted"><h3 className="font-medium">Sources</h3><ul className="mt-1 space-y-0.5">{a.citations.map((c) => <li key={c.metric}><b className="font-medium text-ink">{c.metric}:</b> {c.definition} <code className="font-mono">{c.source}</code></li>)}</ul></div>}
      {a.suggestions.length > 0 && <div className="flex flex-wrap gap-2">{a.suggestions.map((s) => <Button key={s} size="sm" className="h-auto whitespace-normal py-1.5 text-left" onClick={() => onAsk(s)}>{s}</Button>)}</div>}
    </div>
  )
}

/** The conversation lasts for this browser tab and this user; finished turns only, so nothing is left waiting. */
const keyOf = (userId: number) => `zippto:assistant:${userId}`
const load = (key: string): Turn[] => {
  try {
    return (JSON.parse(sessionStorage.getItem(key) ?? '[]') as Turn[]).filter((t) => t.answer || t.error)
  } catch {
    return []
  }
}

export default function Assistant() {
  const status = useAnalysis<Status>('/assistant/status')
  const key = keyOf(useUser().id)
  const [turns, setTurns] = useState<Turn[]>(() => load(key))
  useEffect(() => { sessionStorage.setItem(key, JSON.stringify(turns.filter((t) => t.answer || t.error))) }, [key, turns])
  const [text, setText] = useState('')
  const end = useRef<HTMLDivElement>(null)
  const ask = useMutation({
    mutationFn: (t: Turn) => send<AssistantAnswer>('POST', '/assistant/ask', { question: t.question }),
    onMutate: (t) => setTurns((all) => [...all, t]),
    onSuccess: (answer, t) => setTurns((all) => all.map((x) => (x.id === t.id ? { ...x, answer } : x))),
    onError: (e: Error, t) => setTurns((all) => all.map((x) => (x.id === t.id ? { ...x, error: e.message } : x))),
  })
  const submit = (q: string) => {
    const question = q.trim()
    if (question.length < 3 || ask.isPending) return
    ask.mutate({ id: Date.now(), question })
    setText('')
  }
  useEffect(() => { if (turns.length) end.current?.scrollIntoView({ block: 'end', behavior: 'smooth' }) }, [turns])
  return (
    <>
      <PageHeader title="AI Data Assistant" action={turns.length > 0 && <Button onClick={() => setTurns([])} disabled={ask.isPending}><MessageSquarePlus />New conversation</Button>}>
        {status.data && (status.data.language_model
          ? `Known questions get verified calculations. For others, ${status.data.provider} (${status.data.model}) writes a read-only query, which is checked before it runs.`
          : 'Known questions get verified calculations. No language model is connected, so other questions are declined instead of guessed.')}
      </PageHeader>
      <div className="space-y-5" aria-live="polite">
        {turns.length === 0 && (
          <Card className="p-5">
            <p className="flex items-center gap-2 text-sm font-medium"><Bot className="size-4 text-brand" aria-hidden />Try one of these</p>
            <div className="mt-3 flex flex-wrap gap-2">{status.data?.suggestions.map((s) => <Button key={s} size="sm" className="h-auto whitespace-normal py-1.5 text-left" onClick={() => submit(s)}>{s}</Button>)}</div>
          </Card>
        )}
        {turns.map((t) => (
          <article key={t.id} className="space-y-3">
            <h2 className="ml-auto w-fit max-w-[85%] rounded-2xl rounded-br-sm bg-brand/15 px-4 py-2 text-sm">{t.question}</h2>
            <Card className="p-4 sm:p-5">
              {t.answer ? <Answer a={t.answer} onAsk={submit} /> : t.error ? <p role="alert" className="text-sm text-bad">{t.error}</p> : <p role="status" className="animate-pulse text-sm text-muted">Working on it. A first calculation can take up to half a minute.</p>}
            </Card>
          </article>
        ))}
        <div ref={end} />
      </div>
      <form onSubmit={(e: FormEvent) => { e.preventDefault(); submit(text) }} className="sticky bottom-4 flex gap-2 rounded-xl border border-line bg-surface p-2 shadow-lg">
        <Input aria-label="Your question" placeholder="Ask about orders, margins, cities or the experiment" className="border-0" maxLength={500} value={text} onChange={(e) => setText(e.target.value)} />
        <Button type="submit" variant="primary" disabled={ask.isPending || text.trim().length < 3}><Send /><span className="max-sm:sr-only">Ask</span></Button>
      </form>
    </>
  )
}
