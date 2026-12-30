import { useEffect, useState } from 'react'
import { post, type Doubts, type Part, type Ripple, type Touches } from './api'
import { message, useFresh } from './Ask'
import { when } from './Board'
import { Form } from './ui'

type Act = <T>(path: string, body?: object) => Promise<T>

const STATUS: Record<Part['status'], [string, string]> = {
  planned: ['○', 'Not told yet'], not_told: ['○', 'Not told yet'], told: ['✉', 'Told'], seen: ['◉', 'Has seen it'],
  confirmed: ['✓', 'Confirmed'], on_hold: ['❚❚', 'On hold'], skipped: ['↷', 'Went on without it'], gone: ['✕', 'No longer there'],
}
const some = (n: number, one: string, many = one + 's') => `${n} ${n === 1 ? one : many}`
const who = (x: Part) => x.agent ? `${x.agent}, ${x.mine ? 'your' : `${x.person}’s`} AI` : x.mine ? 'You' : x.person
const Name = ({ x }: { x: { subject: string; value: string } }) => <><b>{x.subject}</b>{x.value && `: ${x.value}`}</>

/** "Affects 4 things and 2 AIs. 3 more should be checked." */
function summary(items: Part[], untouched: number) {
  const must = items.filter(x => x.group === 'must'), check = items.length - must.length
  const ais = new Set(must.map(x => x.agent_id).filter(Boolean)).size
  return [must.length ? `This changes ${some(must.length, 'thing')}${ais ? ` and ${some(ais, 'AI')}` : ''}.` : 'Nothing is known to rely on this.',
    check ? `${check} more should be checked.` : '', untouched ? `${untouched} ${untouched === 1 ? 'is' : 'are'} not affected.` : ''].filter(Boolean).join(' ')
}

const OnlyYou = () => <span className="tag">🔒 Only you</span>

function Checks({ items, chosen, onChoose }: { items: Part[]; chosen?: string[]; onChoose?: (id: string) => void }) {
  const row = (x: Part) => <li key={x.id}>
    {onChoose && !x.only_you ? <label className="check"><input type="checkbox" checked={chosen!.includes(x.id)} onChange={() => onChoose(x.id)} /> <span><b>{x.name}</b> ({who(x)})</span></label>
      : <span><b>{x.name}</b> ({who(x)}) {x.only_you && <OnlyYou />}</span>}
    <small>{x.why}</small></li>
  const near = items.filter(x => x.because !== 'unknown'), unknown = items.filter(x => x.because === 'unknown')
  return <>
    {near.length > 0 && <details open={near.length <= 5}><summary>Should be checked: looks related ({near.length})</summary><ul className="plain">{near.map(row)}</ul></details>}
    {unknown.length > 0 && <details><summary>Should be checked: nobody recorded what these rely on ({unknown.length})</summary><ul className="plain">{unknown.map(row)}</ul></details>}
  </>
}

/** Shown before a person agrees or drops a decision. Worked out now, and not kept. */
export function Touched({ id }: { id: string }) {
  const [found, problem] = useFresh<Touches>(`/api/cards/${id}/touches`, 0)
  if (problem) return <p className="empty">What this touches could not be loaded. {problem}</p>
  if (!found) return <p className="empty" role="status">Working out what this touches…</p>
  if (!found.changes) return null
  const must = found.items.filter(x => x.group === 'must')
  return <div className="touched"><p><b>{summary(found.items, found.untouched)}</b></p>
    {must.length > 0 && <ul className="plain">{must.map(x => <li key={x.id}><b>{x.name}</b> ({who(x)}) {x.only_you && <OnlyYou />} <small>{x.why}</small></li>)}</ul>}
    <Checks items={found.items.filter(x => x.group === 'check')} />
    <p><small>Nobody is told until someone presses “Tell the AIs”.</small></p></div>
}

export function Ripples({ act, tick, now, reload, say, onTold }: { act: Act; tick: number; now: number; reload: () => Promise<void>; say: (words: string) => void; onTold?: () => void }) {
  const [found, problem] = useFresh<{ ripples: Ripple[] }>('/api/ripples', tick)
  const mine = found?.ripples.some(r => r.items.some(x => x.mine && !x.agent && x.status === 'told'))
  useEffect(() => { if (mine) void post('/api/ripples/seen').catch(() => {}) }, [mine])
  const open = found?.ripples.filter(r => r.state !== 'done') ?? [], done = found?.ripples.filter(r => r.state === 'done') ?? []
  const one = (r: Ripple) => <One key={r.id} ripple={r} act={act} now={now} reload={reload} say={say} onTold={onTold} />
  return <section aria-labelledby="h-ripples">
    <h2 id="h-ripples">Changes on their way <span className="count">{open.length}</span></h2>
    <p>When a decision changes, whatever relies on it must catch up, in the right order. An AI hears about it the next time its person uses it.</p>
    {problem && <p className="problem" role="alert">✕ {problem}</p>}
    {!found && !problem && <p role="status">Opening…</p>}
    {found && open.length === 0 && <p className="empty">No change is on its way. Replace or drop a decision, and its plan shows up here.</p>}
    {open.map(one)}
    {done.length > 0 && <details><summary>Finished ({done.length})</summary>{done.map(one)}</details>}
  </section>
}

function One({ ripple: r, act, now, reload, say, onTold }: { ripple: Ripple; act: Act; now: number; reload: () => Promise<void>; say: (words: string) => void; onTold?: () => void }) {
  const [chosen, setChosen] = useState<string[]>([])
  const [busy, setBusy] = useState(false)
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
  const must = r.items.filter(x => x.group === 'must'), check = r.items.filter(x => x.group === 'check')
  const told = must.filter(x => !['planned', 'gone'].includes(x.status))
  const caught = told.filter(x => x.status === 'confirmed').length
  const skipped = must.filter(x => x.status === 'skipped').length
  const title = r.card ? r.kind === 'dropped' ? <><Name x={r.card} /> was dropped</> : <>{r.before.map((x, i) => <span key={x.id}>{i > 0 && ', '}<Name x={x} /></span>)}{r.before.length > 0 && ' became '}<Name x={r.card} /></> : 'A deleted decision changed'
  const steps = [...new Set(must.map(x => x.step))].sort((a, b) => a - b)
  return <article className={`card ripple ${r.state}`}>
    <div className="row"><h3>{title}</h3><span className="tag">{r.paused ? '❚❚ On hold' : r.state === 'planned' ? '○ Waiting for a person' : r.state === 'done' ? skipped ? `Finished, went on without ${skipped}` : '✓ Everyone caught up' : r.state === 'back' ? '↶ Turned back' : `${caught} of ${told.length} confirmed`}</span></div>
    <small>By {r.by}, {when(r.opened_at, now)}</small>
    {r.paused && <p className="against">⚠ Someone objected, so nobody new is told. It goes on when the objection is settled.</p>}
    {r.state === 'back' && <p className="against">↶ The objection won, so the earlier decision is in force again. Everyone who was told gets a correction.</p>}
    {r.state === 'planned' && <p><b>{summary(r.items, r.untouched)}</b></p>}
    {must.length > 0 && <ol className="order">{steps.map((step, i) => <li key={step}>
      <b>{steps.length > 1 ? `Step ${i + 1}` : 'All at the same time'}</b>
      <ul className="plain">{must.filter(x => x.step === step).map(x => <li key={x.part ?? x.id} className={x.status}>
        <div className="row"><span><b>{x.name}</b> ({who(x)}) {x.only_you && <OnlyYou />}</span>
          <span className="tag"><span aria-hidden>{STATUS[x.status][0]} </span>{STATUS[x.status][1]}</span></div>
        <small>{x.why}{x.after.length > 0 && ` Waits for ${x.after.join(', ')}.`}{x.circle && ' These rely on each other in a circle, so a person should look at the order.'}</small>
        <span className="actions">
          {x.can_confirm && <button disabled={busy} onClick={() => send(`/api/changes/${x.part}/confirm`, { result: 'changed' }, 'Confirmed.')}>It is up to date now</button>}
          {x.part && !x.can_confirm && ['told', 'seen'].includes(x.status) && r.may_run && !r.paused &&
            <button className="link" disabled={busy} aria-label={`Go on without ${x.name}`} onClick={() => send(`/api/changes/${x.part}/skip`, {}, 'Going on without it.')}>Go on without it</button>}
        </span></li>)}</ul></li>)}</ol>}
    <Checks items={check} chosen={chosen} onChoose={r.state === 'planned' && r.may_run ? id => setChosen(chosen.includes(id) ? chosen.filter(x => x !== id) : [...chosen, id]) : undefined} />
    {r.state === 'planned' && !r.paused && (r.may_run
      ? <Form button={must.length + chosen.length ? 'Tell the AIs' : 'Finish, nobody needs to be told'} onSend={async () => {
        try {
          await act(`/api/ripples/${r.id}/tell`, { seen: r.seen, include: chosen.filter(id => check.some(x => x.id === id)) })
          say(must.length + chosen.length ? 'The first ones are told. The rest follow when these confirm.' : 'Finished.')
          onTold?.()
        } finally {
          await reload()
        }
      }}>{check.some(x => !x.only_you) && <p><small>Tick what should be told too. The rest stays in this list.</small></p>}</Form>
      : <p className="empty">{r.by} or the decision’s owner can tell the AIs.</p>)}
  </article>
}

/** Two questions that only a person can answer. */
export function DoubtList({ act, tick, reload, say }: { act: Act; tick: number; reload: () => Promise<void>; say: (words: string) => void }) {
  const [found] = useFresh<Doubts>('/api/doubts', tick)
  const [busy, setBusy] = useState(false)
  if (!found || found.disagree.length + found.links.length === 0) return null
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
  const pair = found.disagree[0], link = found.links[0]
  const end = (x: Doubts['disagree'][0]['a']) => <><Name x={x} /> <small>({x.shared ? x.owner : 'only you see this card'})</small></>
  return <>
    {pair && <section aria-labelledby="h-disagree"><h2 id="h-disagree">Do these disagree? <span className="count">{found.disagree.length}</span></h2>
      <div className="pair"><p>{end(pair.a)}</p><p>{end(pair.b)}</p><div className="actions">
        <button disabled={busy} onClick={() => send('/api/disagree', { a: pair.a.id, b: pair.b.id, disagree: true }, 'Both cards show the disagreement now.')}>Yes, they disagree</button>
        <button className="second" disabled={busy} onClick={() => send('/api/disagree', { a: pair.a.id, b: pair.b.id, disagree: false }, 'Atoll will not ask about these two again.')}>No, both can be true</button></div></div></section>}
    {link && <section aria-labelledby="h-links"><h2 id="h-links">Does this rely on that? <span className="count">{found.links.length}</span></h2>
      <div className="pair"><p><b>{link.name}</b>{link.agent && <small> ({link.agent}’s work)</small>}</p><p>may rely on <Name x={link.to} /></p><div className="actions">
        <button disabled={busy} onClick={() => send(`/api/links/${link.id}`, { right: true }, 'Atoll will say so when that decision changes.')}>Yes, it does</button>
        <button className="second" disabled={busy} onClick={() => send(`/api/links/${link.id}`, { right: false }, 'The suggestion is gone.')}>No, it does not</button></div></div></section>}
  </>
}
