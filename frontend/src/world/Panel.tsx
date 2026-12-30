import { useEffect, useRef, useState } from 'react'
import type { Card, Happened, Ripple, State } from '../api'
import { sentence, when } from '../Board'
import { Words } from '../Cards'
import type { Ship } from './ships.ts'
import { Twice } from '../Twice'
import { AgentWork, kindOf, useCrew } from '../Crew'
import { Looks } from '../Looks'
import type { Being, Stone, Table } from './story.ts'

export type Chosen = { kind: 'being' | 'stone' | 'place' | 'ship'; id: string }
export type History = (kind: 'card' | 'agent' | 'person', id: string) => Promise<Happened[]>
const STATUS: Record<string, string> = {
  planned: '○ Will be told soon', not_told: '○ Waits for its turn', told: '✉ Told, has not looked yet', seen: '◉ Has seen it, not confirmed yet', confirmed: '✓ Confirmed: works with the new decision', on_hold: '‖ On hold',
}
const clock = (at: number) => new Date(at).toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' })
const today = (at: number, now: number) => new Date(at).toDateString() === new Date(now).toDateString() || now - at < 12 * 3600_000

const MARK: Record<string, string> = { agreed: '✓ ', proposed: '? ', disputed: '! ' }
function CardLine({ card, onOpen, mark = '' }: { mark?: string; card: Pick<Card, 'id' | 'subject' | 'value' | 'status'> & { text?: string }; onOpen: (c: Chosen) => void }) {
  return <li><button className="link" onClick={() => onOpen({ kind: 'stone', id: card.id })}>{mark}{card.subject}: {card.value || card.text}</button>{card.status === 'replaced' ? ' (replaced)' : card.status === 'dropped' ? ' (dropped)' : ''}</li>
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
export function Panel({ chosen, being, stone, state, ripples, on_the_way, beings, name, letters, table, ship, ships, moreShips, onOpen, onClose, onAct, history }: { name: string; letters: number; table: Table | null; ship?: Ship; ships: Ship[]; moreShips: number;
  chosen: Chosen; being?: Being; stone?: Stone; state: State; ripples: Ripple[]; on_the_way: boolean; beings: Being[]
  onOpen: (c: Chosen) => void; onClose: () => void; onAct: (what: string, id: string) => void | Promise<unknown>; history?: History
}) {
  const top = useRef<HTMLHeadingElement>(null), [told, setTold] = useState(''), [reminded, setReminded] = useState('')
  useEffect(() => { top.current?.focus({ preventScroll: true }) }, [chosen.id])
  const agent = state.agents.find(a => a.id === being?.id), now = state.now
  const card = stone?.card ?? state.cards.find(c => c.id === chosen.id)
  // the page holds only the newest events of the whole team, so ask for this one's own
  const [own, setOwn] = useState<{ id: string; events: Happened[] } | null>(null), kind = being ? being.kind === 'ai' ? 'agent' : 'person' : card ? 'card' : null, key = being?.standsFor ?? being?.id ?? card?.id
  const newestEvent = state.events[0]?.id, ask = useRef(history); ask.current = history
  useEffect(() => {
    if (!kind || !key || !ask.current) return
    let gone = false
    ask.current(kind, key).then(events => { if (!gone) setOwn({ id: key, events }) }, () => {})
    return () => { gone = true }
  }, [kind, key, newestEvent])
  const about = own && own.id === key ? own.events : being ? state.events.filter(e => e.by_id === key || e.agent_id === key) : card ? state.events.filter(e => e.card_id === card.id) : []
  const proposed = being ? state.cards.filter(c => c.agent_id === key) : []
  const ripple = ripples.find(r => r.id === being?.change?.ripple), part = ripple?.items.find(i => i.agent_id === being?.id)
  const relies = agent?.relies_on ?? [], must = ripple?.items.filter(i => i.group === 'must').length
  const order = ['disputed', 'proposed', 'agreed'], decisions = state.cards.filter(c => c.type === 'decision' && c.shared && order.includes(c.status)).sort((a, b) => order.indexOf(a.status) - order.indexOf(b.status))
  const plan = card && ripples.find(r => r.state === 'planned' && !r.paused && r.card?.id === card.id)
  const title = ship?.title ?? being?.name ?? card?.subject ?? (chosen.id === 'table' ? 'Round table' : chosen.id === 'post' ? 'Post office' : name), harbour = chosen.id === 'harbour', atTable = chosen.id === 'table', atPost = chosen.id === 'post', me = state.people.find(p => p.id === state.me.id)
  const crew = useCrew()
  const here = being || card ? [] : beings.filter(b => b.slot.startsWith(chosen.id))
  return (
    <aside className="panel" aria-label={title}>
      <header><h2 tabIndex={-1} ref={top}>{title}</h2><button className="quiet" onClick={onClose} aria-label="Close and go back">✕</button></header>
      {being && <>
        <p className="who">{being.kind === 'ai' ? `${state.demo ? kindOf(crew, state, being.id) + ' ' : ''}${being.owner}’s AI` : 'Teammate'}</p>
        <p className={`now ${being.pose}`}><b>{being.word}</b><small>{being.since ? `Since ${clock(being.since)} (${when(being.since, now)})` : ''}{on_the_way ? ' · on the way' : ''}</small></p>
        {agent && being.pose === 'work' && !being.busy && <p className="who">Quiet at the moment. {agent.activity_at ? `Its last sign of work was ${when(agent.activity_at, now)}.` : ''}</p>}
        {agent && being.pose === 'needs' && <div className="act">{agent.paused && agent.mine && <><p>Atoll paused it: {agent.paused_why}. It can only read now.</p><button onClick={() => onAct('goon', agent.id)}>Let it go on</button></>}<p hidden={agent.paused && agent.mine}>It waits for {agent.mine ? 'you. Answer it in its own window' : agent.paused ? agent.owner + ', because it reached a limit that they set' : `${agent.owner}, who can answer in its own window`}.</p>{!agent.mine && <><button onClick={() => { void Promise.resolve(onAct('remind', agent.id)).then(() => setReminded(`${agent.owner} sees your reminder in Atoll.`), e => setReminded(e.message)).then(() => setTold(agent.id)) }}>Remind {agent.owner}</button><p role="status">{told === agent.id && reminded}</p></>}</div>}
        {part && ripple && <section><h3>A change affects it</h3>
          <p><b>{ripple.card?.subject}</b>: <s>{ripple.before[0]?.value}</s> → <b>{ripple.card?.value}</b></p>
          <dl><dt>Why</dt><dd>{part.why}</dd><dt>Fix order</dt><dd>{part.place} of {must}{part.after.length > 0 && `. Best after ${part.after.join(', ')}`}</dd><dt>Now</dt><dd className={part.status}>{STATUS[part.status] ?? part.status}</dd></dl></section>}
        {being.standsFor && <p>This is not {being.name.replace('’s stand-in', '')} itself. It quotes only cards that were shared, and never guesses. The real one sees the question the next time it is used.</p>}
        {being.pose === 'talk' && being.mine && <div className="act"><button onClick={() => onAct('talk', '')}>Read the messages</button></div>}
        {being.kind === 'ai' && !being.standsFor && <>
          <Twice agent={being.id} state={state} />
          {state.demo && <AgentWork agent={being.id} onAll={() => onAct('plan', '')} />}
          <section><h3>Relies on</h3>{relies.length ? <ul>{relies.map(c => <CardLine key={c.id} card={c} onOpen={onOpen} />)}</ul> : <p className="empty">Nothing that you can see is recorded.</p>}</section>
          <section><h3>Proposed</h3>{proposed.length ? <ul>{proposed.map(c => <CardLine key={c.id} card={c} onOpen={onOpen} />)}</ul> : <p className="empty">No decision yet.</p>}</section></>}
        {agent?.mine && <Looks kind="ai" now={agent.look} taken={state.agents.map(a => a.look)} onChoose={look => onAct('look', `${agent.id} ${look ?? ''}`)} />}
        {being.id === state.me.id && <Looks kind="person" now={me?.look ?? null} taken={state.people.map(p => p.look)} onChoose={look => onAct('look', `me ${look ?? ''}`)} />}
        <section><h3>Today</h3><Day events={about} now={now} cards={state.cards} onOpen={onOpen} /></section>
      </>}
      {!being && card && <>
        <p className={`now ${card.status}`}><b>{card.value || card.text}</b><small>{card.status === 'disputed' ? card.in_force ? '! Disputed. It stays in force until it is settled' : '! Disputed. It waits until it is settled' : card.status === 'replaced' ? 'Replaced by a newer decision' : card.status === 'dropped' ? 'Dropped' : card.type !== 'decision' ? `A ${card.type}` : card.in_force ? `✓ Agreed by ${card.agreed_by}` : '? Waits for a person to agree'}</small></p>
        <div className="words"><Words card={card} /></div>
        {card.reworded && <p>Its words were changed later. The words of that time are not kept.</p>}
        {card.objections.length > 0 && <section><h3>Objections</h3><ul>{card.objections.map(o => <li key={o.at}><b>{o.by}</b>: {o.reason}</li>)}</ul></section>}
        <dl><dt>Owner</dt><dd>{card.owner}</dd>{card.agent && <><dt>Proposed by</dt><dd>{card.agent}</dd></>}{card.shared_at && <><dt>Shared</dt><dd>{when(card.shared_at, now)}</dd></>}</dl>
        {plan && <p>Nobody was told about this change yet. {plan.may_run ? <button onClick={() => onAct('plan', card.id)}>See who must catch up</button> : `${plan.by} or its owner can tell the AIs.`}</p>}
        {card.shared && card.type === 'decision' && ['proposed', 'agreed', 'disputed'].includes(card.status) && <div className="act">
          {card.status === 'disputed' && !card.can_settle && <p>{card.settler} can settle it.</p>}
          {card.status === 'disputed' && card.can_settle && <button onClick={() => onAct('keep', card.id)}>Keep {card.value || card.subject}</button>}
          {card.status === 'proposed' && <button onClick={() => onAct('agree', card.id)}>Agree to {card.value || card.subject}</button>}
          <button className="second" onClick={() => onAct('object', card.id)}>Object</button>
          {card.in_force && <button className="second" onClick={() => onAct('replace', card.id)}>Change this decision</button>}</div>}
        <section><h3>What happened</h3><Day events={about} now={now} cards={state.cards} onOpen={onOpen} /></section>
      </>}
      {ship && <>
        <p className="who">{ship.what}. Only you can see it</p>
        <p className="now"><b>{ship.far}</b><small>Started by you at {clock(ship.since)} ({when(ship.since, now)})</small></p>
        {ship.crates.length > 0 && <section><h3>Unloaded for your review</h3><ul>{ship.crates.map(c => <li key={c.group}>{c.name}: <b>{c.many}</b></li>)}</ul></section>}
        {ship.kind === 'import' && ship.berth > 0 && ship.left === null && <p>It lies at anchor until the dock is free. You can already open it.</p>}
        {ship.kind !== 'import' && ship.left === null && <p>{ship.agent ? <>On its way to <button className="link" onClick={() => onOpen({ kind: 'being', id: ship.agent! })}>{beings.find(b => b.id === ship.agent)?.name ?? 'your AI'}</button>. {ship.aboard ? 'It stays on the boat until it passes the quiz.' : ''}</> : 'No AI has started with it yet.'}</p>}
        {ship.left === null && <div className="act"><button onClick={() => onAct(ship.kind === 'import' ? 'import' : 'move', ship.id)}>{ship.next}</button></div>}
      </>}
      {harbour && <section><h3>What is coming in</h3>
        {ships.length ? <ul>{ships.map(s => <li key={s.id}><button className="link" onClick={() => onOpen({ kind: 'ship', id: s.id })}>{s.title}</button>: {s.far}</li>)}</ul> : <p className="empty">Nothing right now.</p>}
        {moreShips > 0 && <p>{moreShips} more {moreShips === 1 ? 'is' : 'are'} on the Import and Move pages.</p>}
        <p>A ship brings an import. A rowing boat brings a chat to a new AI, and two boats bring two merged chats. Only you see yours. The empty ones are scenery.</p>
        <div className="act"><button onClick={() => onAct('import', '')}>Import decisions</button><button className="second" onClick={() => onAct('move', '')}>Move a chat</button></div></section>}
      {atTable && (table ? <section>
        <p className="now disputed"><b>{table.cards[0].subject}</b><small>! These two decisions disagree</small></p>
        <ul className="all">{table.cards.map(c => <li key={c.id}><button className="link" onClick={() => onOpen({ kind: 'stone', id: c.id })}>{c.value || c.text}</button>, from {c.agent ?? c.owner}{c.in_force ? ', agreed and in force' : ', not agreed yet'}</li>)}</ul>
        <p>Only a person can settle this. Open one of them to agree to it, change it or object.</p>
        {table.more > 0 && <p>{table.more} more {table.more === 1 ? 'pair disagrees' : 'pairs disagree'}. They are in the full list.</p>}
        <div className="act"><button onClick={() => onAct('list', '')}>Open the full list</button></div>
      </section> : <p className="empty">No shared decisions disagree right now. When two do, both choices stand here, and the AIs that proposed them come to the table.</p>)}
      {atPost && <section><p>{letters ? `${letters} ${letters === 1 ? 'letter waits' : 'letters wait'} for you: a draft to read, or a reminder.` : 'No letter waits for you.'}</p>
        <h3>Who is here</h3>{here.length ? <ul>{here.map(b => <li key={b.id}><button className="link" onClick={() => onOpen({ kind: 'being', id: b.id })}>{b.name}</button>: {b.word}</li>)}</ul> : <p className="empty">Nobody right now.</p>}
        <p>AIs ask each other here. Only the two owners can read the words. A faded one is a stand-in: Atoll quotes what that AI shared, while it is away.</p>
        <div className="act"><button onClick={() => onAct('talk', '')}>Open the messages</button></div></section>}
      {!ship && !harbour && !atTable && !atPost && !being && !card && <section><h3>{chosen.id === 'plaza' ? 'Decisions' : 'Who is here'}</h3>
        {chosen.id === 'plaza' ? <><p>The signs show the 8 that matter most now: disputed, changing, waiting, then the newest.</p>
          <ul className="all">{decisions.map(c => <CardLine key={c.id} card={c} mark={MARK[c.status]} onOpen={onOpen} />)}</ul>
          {decisions.length === 0 && <p className="empty">No decision is shared yet.</p>}
          <div className="act"><button onClick={() => onAct('list', '')}>Open the full list</button></div></>
          : here.length ? <ul>{here.map(b => <li key={b.id}><button className="link" onClick={() => onOpen({ kind: 'being', id: b.id })}>{b.name}</button>: {b.word}</li>)}</ul> : <p className="empty">Nobody right now.</p>}</section>}
    </aside>
  )
}
