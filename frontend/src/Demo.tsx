import { useEffect, useRef, useState } from 'react'
import { newKey, post, Refused, type Card, type Ripple, type State } from './api'
import { message, useFresh } from './Ask'
import { useCrew } from './Crew'

type Act = <T>(path: string, body?: object) => Promise<T>
type Page = 'island' | 'board' | 'ripple' | 'move'

const NAME = 'atoll-demo'
/** Remembers that a demo was open here, so that the first page can say what happened to it. */
export const hadDemo = (yes: boolean) => { try { if (yes) localStorage.setItem(NAME, '1'); else localStorage.removeItem(NAME) } catch { /* storage is turned off */ } }
const ended = () => { try { return localStorage.getItem(NAME) === '1' } catch { return false } }
const clockTime = (at: number) => new Date(at).toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' })

/** The first thing a visitor sees. */
export function TryDemo({ onIn }: { onIn: () => Promise<void> }) {
  const [busy, setBusy] = useState(false)
  const [say, setSay] = useState('')
  const [over] = useState(ended)
  const key = useRef(newKey())
  async function start() {
    setBusy(true)
    setSay('')
    try {
      await post('/api/demo', {}, key.current)
      await onIn()
    } catch (error) {
      if (error instanceof Refused && error.code === 'signed_in') await onIn()
      else setSay(message(error))
    }
    setBusy(false)
  }
  return (
    <div className="try">
      {over && <p className="notice" role="status"><b>Your demo copy has ended and was deleted.</b> You can start a new one.</p>}
      <button className="big" disabled={busy} onClick={start}>{busy ? 'Building your island…' : over ? 'Start a new demo' : 'Try the demo'}</button>
      <small>No sign-up. You get your own copy of a simulated team for 2 hours.</small>
      {say && <p className="notice" role="status">{say}</p>}
      <img src="/island.jpg" width={1200} height={640} alt="The island of the demo team: workshops of five AIs, a round table where two of them disagree, and signs for decisions." />
    </div>
  )
}

/** Above the page in a demo copy: what is not real, what goes where, and what to try next. */
export function DemoBar({ state, view, act, reload, go, say, onAgree, onReplay, onConnect }: {
  state: State; view: string; act: Act; reload: () => Promise<void>; go: (page: Page) => void; say: (words: string) => void
  onAgree: (card: Card) => void; onReplay: () => void; onConnect: () => void
}) {
  const demo = state.demo!
  const [open, setOpen] = useState(true)
  const [busy, setBusy] = useState(false)
  const helper = state.helper
  const used = demo.left <= 0 || demo.day_over
  async function run(what: () => Promise<unknown>) {
    setBusy(true)
    try { await what() } catch (error) { say(message(error)) }
    await reload()
    setBusy(false)
  }
  const box = useRef<HTMLElement>(null)
  useEffect(() => { // on the island this floats, so what lies under it has to know how tall it is
    const root = document.documentElement, watch = new ResizeObserver(() => root.style.setProperty('--under', `${box.current?.offsetHeight ?? 0}px`))
    watch.observe(box.current!)
    return () => { watch.disconnect(); root.style.removeProperty('--under') }
  }, [])
  const again = () => run(async () => { await post('/api/demo', { fresh: true }); go('island') })
  return (
    <section className="demo" aria-label="Demo" ref={box}>
      <p className="real">{demo.crew_off ? <><b>Simulated team.</b> Nobody here is real, and a script moves the AIs, because no AI model can work now: {demo.crew_off}</> : <><b>Real AI agents, made-up team.</b> The people are invented and played by a script. After a decision changes, three agents do their work with a real AI model.</>} Only you see this copy. It is deleted at {clockTime(demo.until)}.{' '}
        {helper?.on && !used ? <>What you type goes to {helper.company}’s hosted model, so <b>type nothing private</b>. {demo.left} of {demo.calls} calls left.</>
          : helper?.on ? <>The demo’s calls to the hosted model are used up {demo.left <= 0 ? 'for this copy' : 'for today'}, so Atoll’s own rules answer now.</>
            : <>Atoll’s own rules answer here, without a model.</>}{' '}
        <button className="link" disabled={busy} onClick={again}>Start over</button>
        {!open && <button className="link" onClick={() => setOpen(true)}>Open the guide</button>}</p>
      {open && <Guide state={state} view={view} busy={busy} go={go} onAgree={onAgree} onReplay={onReplay} onConnect={onConnect} onClose={() => setOpen(false)}
        onTell={r => run(async () => { await act(`/api/ripples/${r.id}/tell`, { seen: r.seen, include: [] }); go('island') })} />}
    </section>
  )
}

function Guide({ state, view, busy, go, onAgree, onTell, onReplay, onConnect, onClose }: {
  state: State; view: string; busy: boolean; go: (page: Page) => void; onAgree: (card: Card) => void; onTell: (r: Ripple) => void; onReplay: () => void; onConnect: () => void; onClose: () => void
}) {
  const [found] = useFresh<{ ripples: Ripple[] }>('/api/ripples', state.now)
  const at = useRef<HTMLParagraphElement>(null), crew = useCrew()
  const offer = state.cards.find(c => c.value === 'Postgres' && c.status === 'proposed' && c.would_replace.length > 0)
  const ripple = found?.ripples.find(r => r.card?.value === 'Postgres' && r.kind === 'replaced')
  const must = ripple?.items.filter(i => i.group === 'must') ?? [], done = must.filter(i => i.status === 'confirmed').length
  const step = offer ? 1 : ripple?.state === 'planned' ? 2 : ripple?.state === 'running' ? 3 : 4
  const before = useRef(step)
  useEffect(() => { if (before.current !== step && document.activeElement === document.body) at.current?.focus({ preventScroll: true }); before.current = step }, [step])
  if (!found) return null
  const waiting = crew?.runs.find(r => r.waits && r.ripple === ripple?.id), demo = state.demo!
  const ais = new Set(must.map(i => i.agent_id).filter(Boolean)).size
  return (
    <div className="guide" role="group" aria-label="Guide">
      <p ref={at} tabIndex={-1} role="status">
        {step === 1 && <><b>1 of 3.</b> You are {state.me.name}, who owns this team. Two AIs disagree at the table. The team keeps its bookings in MongoDB, but three rooms were booked twice, so your Claude proposes Postgres. Only a person can decide.</>}
        {step === 2 && <><b>2 of 3.</b> You decided, but nobody knows yet. {must.length} things still follow MongoDB, and {ais} AIs work on them. Atoll found them and their order.</>}
        {step === 3 && <><b>3 of 3.</b> {ripple!.paused ? 'The change is on hold, because somebody objected.' : waiting ? <><b>{waiting.agent} needs you.</b> {waiting.reason}</> : <>{demo.crew_off ? 'Watch the island.' : 'Three real AI agents work now. Each reads its brief, changes its own file, and the Critic checks it.'} An AI turns green only when it confirms. <b>{done} of {must.length}</b> are done.</>}</>}
        {step === 4 && <><b>{ripple?.state === 'done' && done ? `✓ All ${done} caught up. ` : ''}What next?</b> Ask Atoll why something was decided, move a long chat to a new AI, or replay the night.</>}
      </p>
      <div className="actions">
        {step === 1 && <button disabled={busy} onClick={() => onAgree(offer!)}>Decide for Postgres</button>}
        {step === 2 && <><button disabled={busy} onClick={() => onTell(ripple!)}>Tell the AIs and watch</button>
          {view !== 'ripple' && <button className="second" onClick={() => go('ripple')}>See the plan first</button>}</>}
        {step === 3 && waiting && view !== 'ripple' && <button onClick={() => go('ripple')}>See what it did</button>}
        {step === 3 && !waiting && view !== 'island' && <button onClick={() => go('island')}>Watch it on the island</button>}
        {step === 4 && <>{!!crew?.runs.length && view !== 'ripple' && <button onClick={() => go('ripple')}>See what the agents did</button>}<button className="second" onClick={() => go('board')}>Ask a question</button><button className="second" onClick={() => go('move')}>Move a chat</button>
          <button className="second" onClick={onReplay}>Replay the night</button>
          <button className="second" onClick={onConnect}>Connect your own AI</button></>}
        <button className="link" onClick={onClose}>Close the guide</button>
      </div>
    </div>
  )
}
