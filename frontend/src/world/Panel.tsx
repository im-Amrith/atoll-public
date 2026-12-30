import { useEffect, useRef } from 'react'
import type { Card, Happened, Ripple, State } from '../api'
import { sentence, when } from '../Board'
import type { Being, Stone } from './story.ts'

export type Chosen = { kind: 'being' | 'stone' | 'place'; id: string }
const STATUS: Record<string, string> = {
  planned: '○ Will be told soon', not_told: '○ Waits for its turn', told: '✉ Told, has not looked yet', seen: '◉ Has seen it, not confirmed yet', confirmed: '✓ Confirmed: works with the new decision', on_hold: '‖ On hold',
}
const clock = (at: number) => new Date(at).toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' })
const today = (at: number, now: number) => new Date(at).toDateString() === new Date(now).toDateString() || now - at < 12 * 3600_000

function CardLine({ card, onOpen }: { card: Card; onOpen: (c: Chosen) => void }) {
  return <li><button className="link" onClick={() => onOpen({ kind: 'stone', id: card.id })}>{card.subject}: {card.value || card.text}</button></li>
}

function Day({ events, now, onOpen, cards }: { events: Happened[]; now: number; onOpen: (c: Chosen) => void; cards: Card[] }) {
  const some = events.filter(e => today(e.at, now)).slice(0, 30)
  if (!some.length) return <p className="empty">Nothing today.</p>
  return <ol className="day">{some.map(e => (
    <li key={e.id}><details><summary><time>{clock(e.at)}</time> {sentence(e)}</summary>
      <dl><dt>When</dt><dd>{new Date(e.at).toLocaleString()}</dd><dt>By</dt><dd>{e.by}{e.by_ai ? ', an AI' : ''}</dd><dt>Kind</dt><dd>{e.kind.replaceAll('_', ' ')}</dd></dl>
      {e.card_id && cards.some(c => c.id === e.card_id) && <button className="link" onClick={() => onOpen({ kind: 'stone', id: e.card_id! })}>Open the decision</button>}
    </details></li>))}</ol>
}

/** Everything about one AI, person, decision or building, in ordinary text. It shows only what the server gave this viewer. */
export function Panel({ chosen, being, stone, state, ripples, on_the_way, beings, onOpen, onClose, onAct }: {
  chosen: Chosen; being?: Being; stone?: Stone; state: State; ripples: Ripple[]; on_the_way: boolean; beings: Being[]
  onOpen: (c: Chosen) => void; onClose: () => void; onAct: (what: string, id: string) => void
}) {
  const top = useRef<HTMLHeadingElement>(null)
  useEffect(() => { top.current?.focus({ preventScroll: true }) }, [chosen.id])
  const agent = state.agents.find(a => a.id === being?.id), now = state.now
  const card = stone?.card ?? state.cards.find(c => c.id === chosen.id)
  const about = being ? state.events.filter(e => e.by === being.name || e.agent === being.name) : card ? state.events.filter(e => e.card_id === card.id) : []
  const proposed = being ? state.cards.filter(c => c.agent === being.name) : []
  const ripple = ripples.find(r => r.id === being?.change?.ripple), part = ripple?.items.find(i => i.agent_id === being?.id)
  const relies = being ? state.cards.filter(c => c.relied_on_by.some(b => proposed.some(p => p.id === b.id)) || agent?.relies_on?.some(b => b.id === c.id) || ripple?.card?.id === c.id) : []
  const title = being?.name ?? card?.subject ?? (chosen.id === 'library' ? 'Library' : chosen.id === 'plaza' ? 'Plaza' : 'Workshop')
  const here = being || card ? [] : beings.filter(b => b.slot.startsWith(chosen.id))
  return (
    <aside className="panel" aria-label={title}>
      <header><h2 tabIndex={-1} ref={top}>{title}</h2><button className="quiet" onClick={onClose} aria-label="Close and go back">✕</button></header>
      {being && <>
        <p className="who">{being.kind === 'ai' ? `${being.owner}’s AI` : 'Teammate'}</p>
        <p className={`now ${being.pose}`}><b>{being.word}</b><small>{being.since ? `Since ${clock(being.since)} (${when(being.since, now)})` : ''}{on_the_way ? ' · on the way' : ''}</small></p>
        {agent && being.pose === 'needs' && <div className="act"><p>It waits for {agent.mine ? 'you' : agent.owner}.</p>
          {agent.mine ? <button onClick={() => onAct('answer', agent.id)}>Answer it</button> : <button onClick={() => onAct('remind', agent.id)}>Remind {agent.owner}</button>}</div>}
        {part && ripple && <section><h3>A change affects it</h3>
          <p><b>{ripple.card?.subject}</b>: <s>{ripple.before[0]?.value}</s> → <b>{ripple.card?.value}</b></p>
          <dl><dt>Why</dt><dd>{part.why}</dd><dt>Fix order</dt><dd>{part.place} of {ripple.items.length}{part.after.length > 0 && `. Best after ${part.after.join(', ')}`}</dd><dt>Now</dt><dd className={part.status}>{STATUS[part.status] ?? part.status}</dd></dl></section>}
        {being.kind === 'ai' && <>
          <section><h3>Relies on</h3>{relies.length ? <ul>{relies.map(c => <CardLine key={c.id} card={c} onOpen={onOpen} />)}</ul> : <p className="empty">{agent?.relies_on ? 'Nothing recorded.' : 'Not known here yet.'}</p>}</section>
          <section><h3>Proposed</h3>{proposed.length ? <ul>{proposed.map(c => <CardLine key={c.id} card={c} onOpen={onOpen} />)}</ul> : <p className="empty">No decision yet.</p>}</section></>}
        <section><h3>Today</h3><Day events={about} now={now} cards={state.cards} onOpen={onOpen} /></section>
      </>}
      {!being && card && <>
        <p className={`now ${card.status}`}><b>{card.value || card.text}</b><small>{card.status === 'disputed' ? '! Disputed. It stays in force until it is settled' : card.in_force ? `✓ Agreed by ${card.agreed_by}` : '? Waits for a person to agree'}</small></p>
        {card.reason && <section><h3>Why</h3><p>{card.reason}</p></section>}
        {card.objections.length > 0 && <section><h3>Objections</h3><ul>{card.objections.map(o => <li key={o.at}><b>{o.by}</b>: {o.reason}</li>)}</ul></section>}
        <dl><dt>Owner</dt><dd>{card.owner}</dd>{card.agent && <><dt>Proposed by</dt><dd>{card.agent}</dd></>}{card.shared_at && <><dt>Shared</dt><dd>{when(card.shared_at, now)}</dd></>}</dl>
        {(card.status !== 'agreed') && <div className="act"><p>{card.status === 'disputed' ? `${card.settler} can settle it.` : 'Any teammate can agree.'}</p>
          <button onClick={() => onAct(card.status === 'disputed' ? 'settle' : 'agree', card.id)}>{card.status === 'disputed' ? 'Settle it' : `Agree to ${card.value}`}</button></div>}
        <section><h3>What happened</h3><Day events={about} now={now} cards={state.cards} onOpen={onOpen} /></section>
      </>}
      {!being && !card && <section><h3>{chosen.id === 'plaza' ? 'Decisions' : 'Who is here'}</h3>
        {chosen.id === 'plaza' ? <ul>{state.cards.filter(c => c.type === 'decision').map(c => <CardLine key={c.id} card={c} onOpen={onOpen} />)}</ul>
          : here.length ? <ul>{here.map(b => <li key={b.id}><button className="link" onClick={() => onOpen({ kind: 'being', id: b.id })}>{b.name}</button>: {b.word}</li>)}</ul> : <p className="empty">Nobody right now.</p>}</section>}
    </aside>
  )
}
