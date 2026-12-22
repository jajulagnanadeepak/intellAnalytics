import { Fragment } from 'react'

const ENTITIES: Record<string, string> = { '&lt;': '<', '&gt;': '>', '&quot;': '"', '&amp;': '&' }
/** Report text uses <b> and escaped characters only. It is turned into elements, never injected as HTML. */
export function Rich({ text }: { text: string }) {
  const decode = (s: string) => s.replace(/&(lt|gt|quot|amp);/g, (m) => ENTITIES[m] ?? m)
  return <>{text.split(/(<b>.*?<\/b>)/).map((part, i) => part.startsWith('<b>') ? <strong key={i}>{decode(part.slice(3, -4))}</strong> : <Fragment key={i}>{decode(part)}</Fragment>)}</>
}
