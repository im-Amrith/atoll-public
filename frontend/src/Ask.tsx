import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { get, post, Refused, zone, type Answer, type Card, type Leaving, type Subjects, type Week } from './api'
import { QUESTIONS } from './questions'
import { Problem } from './ui'

type Act = <T>(path: string, body?: object) => Promise<T>
type List = (cards: Card[], full?: boolean) => ReactNode
export const message = (error: unknown) => error instanceof Refused ? error.message : 'Something went wrong. Try again.'
const SURE = { recorded: ['✓', 'Recorded'], unsure: ['?', 'Not sure'], nothing: ['○', 'Nothing recorded'] } as const

const flying = new Map<string, Promise<unknown>>()
/** Two parts of the page that want the same thing at the same moment share one request. The free server is slow. */
function once<T>(path: string, tick: number): Promise<T> {
  const what = `${tick} ${path}`, there = flying.get(what)
  if (there) return there as Promise<T>
  const request = get<T>(path).finally(() => flying.delete(what))
  flying.set(what, request)
  return request
}

/** The newest value, but at most once in this time. The last one always arrives. */
export function useSlowly(value: number, ms: number): number {
  const [slow, setSlow] = useState(value), at = useRef(0)
  useEffect(() => {
    const t = window.setTimeout(() => { at.current = Date.now(); setSlow(value) }, Math.max(0, at.current + ms - Date.now()))
    return () => clearTimeout(t)
  }, [value, ms])
  return ms ? slow : value
}

/** Loads something again whenever the team's record changes. Shows the last answer meanwhile. */
export function useFresh<T>(path: string, tick: number): [T | null, string] {
  const [found, setFound] = useState<{ path: string; data: T } | null>(null)
  const [problem, setProblem] = useState('')
  useEffect(() => {
    let gone = false
    once<T>(path, tick).then(data => { if (!gone) { setFound({ path, data }); setProblem('') } }, error => { if (!gone) setProblem(message(error)) })
    return () => { gone = true }
  }, [path, tick])
  return [found?.path === path ? found.data : null, problem]
}

/** tick changes only when a card did, because asking again can cost a call of the hosted model. */
export function Ask({ list, tick, offer }: { list: List; tick: string; offer?: boolean }) {
  const [words, setWords] = useState('')
  const [asked, setAsked] = useState('')
  const [answer, setAnswer] = useState<Answer | null>(null)
  const [problem, setProblem] = useState('')
  const [busy, setBusy] = useState(false)
  const turn = useRef(0)
  async function ask(question: string) {
    const mine = ++turn.current
    setBusy(true)
    try {
      const next = await post<Answer>('/api/ask', { question, zone: zone() })
      if (mine === turn.current) { setAnswer(next); setProblem('') }
    } catch (error) {
      if (mine === turn.current) setProblem(message(error))
    }
    if (mine === turn.current) setBusy(false)
  }
  const again = useRef(() => {})
  again.current = () => { if (asked) void ask(asked) }
  useEffect(() => again.current(), [tick]) // the cards in the answer may have changed

  function start(question: string) {
    if (!question) return
    setAnswer(null)
    setAsked(question)
    void ask(question)
  }
  const send = (e: FormEvent) => { e.preventDefault(); start(words.trim()) }
  const clear = () => { turn.current++; setAsked(''); setAnswer(null); setWords(''); setProblem(''); setBusy(false) }
  const one = answer?.sure === 'recorded' && !answer.time && answer.cards.length > 0 // one card answers it, so it is shown large
  return (
    <section className={answer ? 'ask has-answer' : 'ask'} aria-labelledby="h-ask">
      <h2 id="h-ask">What did we decide?</h2>
      <form onSubmit={send} role="search">
        <input type="text" aria-labelledby="h-ask" maxLength={500} value={words} onChange={e => setWords(e.target.value)}
          placeholder="Why did we choose Postgres?" />
        <button disabled={busy && !answer}>{busy && !answer ? 'Looking…' : 'Ask'}</button>
      </form>
      {!offer && <p className="examples">For example: Why did we choose this? What did we decide last week?</p>}
      {offer && <div className="actions examples" role="group" aria-label="Questions to try">{QUESTIONS.map(([q]) =>
        <button key={q} className="second" onClick={() => { setWords(q); start(q) }}>{q}</button>)}</div>}
      <Problem>{problem}</Problem>
      <div role="status">{answer && <>
        <p className={`answer ${answer.sure}`}><span className="tag"><span aria-hidden>{SURE[answer.sure][0]} </span>{SURE[answer.sure][1]}</span> <span className={one ? 'hide' : ''}>{answer.say}</span></p>
        {answer.helped && <small>{answer.helped} matched your question to this card. The words are the card’s own.</small>}
        {answer.sure === 'nothing' && <p className="empty">Try other words, or write it down once you decide.</p>}
      </>}</div>
      {answer && one && <div className="hero">{list(answer.cards.slice(0, 1), true)}</div>}
      {answer && answer.cards.length > (one ? 1 : 0) && list(answer.cards.slice(one ? 1 : 0))}
      {answer && <button className="link" onClick={clear}>Clear the answer</button>}
    </section>
  )
}

/** Atoll only suggests. A person decides whether two subjects are the same. */
export function SameSubjects({ act, tick, reload, say }: { act: Act; tick: number; reload: () => Promise<void>; say: (words: string) => void }) {
  const [found] = useFresh<Subjects>('/api/subjects', tick)
  const [busy, setBusy] = useState(false)
  if (!found || found.suggested.length + found.made.length === 0) return null
  const end = (x: Subjects['suggested'][0]['a']) => <><b>{x.subject}</b>{x.value && `: ${x.value}`} <small>({x.shared ? x.owner : 'only you see this card'})</small></>
  async function send(path: string, body: object, words: string) {
    setBusy(true)
    try {
      await act(path, body)
      say(words)
    } catch (error) {
      say(message(error))
    }
    await reload()
    setBusy(false)
  }
  const [first, ...more] = found.suggested
  return (
    <section aria-labelledby="h-same" className="same">
      <h2 id="h-same">Same subject?</h2>
      {first ? <div className="pair">
        <p>{end(first.a)}</p><p>{end(first.b)}</p>
        <div className="actions">
          <button disabled={busy} onClick={() => send('/api/subjects', { a: first.a.id, b: first.b.id, same: true }, 'Joined. Atoll now warns you if these cards disagree.')}>Same subject</button>
          <button className="second" disabled={busy} onClick={() => send('/api/subjects', { a: first.a.id, b: first.b.id, same: false }, 'Kept apart. Atoll will not ask again.')}>Different</button>
          {more.length > 0 && <small>{more.length} more after this</small>}
        </div>
      </div> : <p className="empty">Nothing to compare now.</p>}
      {found.made.length > 0 && <details><summary>Answered before ({found.made.length})</summary><ul className="plain">{found.made.map(m => (
        <li key={m.id}><p>{end(m.a)} {m.same ? 'is the same as' : 'is not the same as'} {end(m.b)}</p>
          <small>{m.by} said so.{m.only_you && ' This works only for you, until your card is shared.'}</small>{' '}
          <button className="link" disabled={busy} aria-label={`Undo for ${m.a.subject} and ${m.b.subject}`}
            onClick={() => send(`/api/subjects/${m.id}/undo`, {}, 'Undone.')}>Undo</button></li>))}</ul></details>}
    </section>
  )
}

export function Monday({ list, tick }: { list: List; tick: number }) {
  const [back, setBack] = useState(1)
  const [week, problem] = useFresh<Week>(`/api/week?back=${back}&zone=${encodeURIComponent(zone())}`, tick)
  const day = (at: number) => new Date(at).toLocaleDateString(undefined, { weekday: 'short', day: 'numeric', month: 'short' })
  const part = (id: string, title: string, cards: Card[], none: string) => (
    <section aria-labelledby={id}><h3 id={id}>{title} <span className="count">{cards.length}</span></h3>
      {cards.length ? list(cards) : <p className="empty">{none}</p>}</section>)
  return (
    <section aria-labelledby="h-week" className="week">
      <h2 id="h-week">{back === 1 ? 'Last week' : back === 0 ? 'This week so far' : `${back} weeks ago`}</h2>
      <div className="actions">
        <button className="second" onClick={() => setBack(back + 1)}>Earlier week</button>
        <button className="second" disabled={back === 0} onClick={() => setBack(back - 1)}>Later week</button>
        {week && <span role="status">{day(week.from)} to {day(week.to)}</span>}
      </div>
      <Problem>{problem}</Problem>
      {week && <>
        {part('w1', 'Decided', week.decided, 'Nothing was agreed in this week.')}
        {part('w2', 'Changed', week.changed, 'No decision was replaced or dropped.')}
        {part('w3', 'Still open today', week.open, 'Nothing is open.')}
      </>}
    </section>
  )
}

const GAP: Record<string, string> = { reason: 'no reason', proof: 'no proof', private: 'only you can see it' }

/** Before someone leaves: what only they can explain. */
export function OnlyTheyKnow({ id, me, tick, onExplain }: { id: string; me: boolean; tick: number; onExplain?: (c: Card) => void }) {
  const [found, problem] = useFresh<Leaving>(`/api/people/${id}/leaving`, tick)
  if (!found) return <Problem>{problem}</Problem>
  if (!found.total) return <p>✓ {me ? 'Every card of yours' : `Every shared card by ${found.person.name}`} has its reason and proof, or someone else can explain it.</p>
  return <>
    <p>{me ? 'Only you' : `Only ${found.person.name}`} can explain {found.total === 1 ? 'this card' : `these ${found.total} cards`}. {me ? 'Write' : 'Ask them to write'} down why while there is time.</p>
    <ul className="plain">{found.cards.map(({ card: c, missing }) => (
      <li key={c.id}><b>{c.subject}</b>{c.value && `: ${c.value}`} <small>({missing.map(m => GAP[m]).join(', ')})</small>{' '}
        {onExplain && <button className="link" aria-label={`Write why: ${c.subject}`} onClick={() => onExplain(c)}>Write why</button>}</li>))}</ul>
  </>
}
