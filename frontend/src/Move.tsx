import { useEffect, useId, useRef, useState } from 'react'
import { get, type Card, type ToMove } from './api'
import { message } from './Ask'
import { Copy, Field, Form, NoPasswords, Problem } from './ui'

type Act = <T>(path: string, body?: object) => Promise<T>
type Moved = {
  id: string; goal: string; state: 'open' | 'running' | 'done'; round: number; agent: string | null; pack: string; private: boolean
  questions: number; scores: number[]; missing: { id: string; question: string }[]
}

type Brief = { id: string; subject: string; value: string; text: string; in_force: boolean }
type Pair = { kind: 'both' | 'disagree' | 'first' | 'second'; first: Brief | null; second: Brief | null }

/** Moving a chat: choose what goes, hand it over, and watch how much of it arrived. */
export function Move({ act, tick, cards, me, from, onUsed, first, demo }: { demo: boolean; first: string; act: Act; tick: number; cards: Card[]; me: string; from: ToMove | null; onUsed: () => void }) {
  const [moves, setMoves] = useState<Moved[] | null>(null)
  const [problem, setProblem] = useState('')
  const [goal, setGoal] = useState(from?.goal ?? '')
  const [next, setNext] = useState(from?.next_step ?? '')
  const [summary, setSummary] = useState(from?.summary ?? '')
  const [chosen, setChosen] = useState<Set<string>>(new Set(from?.cards))
  const [code, setCode] = useState('')
  const [open, setOpen] = useState<[Brief, Brief][]>([])
  const [merged, setMerged] = useState(false)
  const [look, setLook] = useState(true)
  const seen = useRef(false)
  useEffect(() => { // from the island: go to the move that was clicked
    const at = !seen.current && first && document.getElementById('move-' + first)
    if (at) { seen.current = true; at.scrollIntoView(); at.focus({ preventScroll: true }) }
  }, [moves, first])
  const load = () => get<{ handoffs: Moved[] }>('/api/handoffs').then(x => { setMoves(x.handoffs); setProblem('') }, e => setProblem(message(e)))
  useEffect(() => { void load() }, [tick])
  const live = cards.filter(c => ['proposed', 'agreed', 'disputed'].includes(c.status))
  const picked = live.filter(c => chosen.has(c.id))
  const pick = (id: string, on: boolean) => setChosen(old => { const now = new Set(old); if (on) now.add(id); else now.delete(id); return now })

  return (
    <>
      <section aria-labelledby="h-move">
        <h2 id="h-move">Move a chat</h2>
        <p>A chat that got too long can go on in a new one, in any tool or account. First bring the old chat in under <b>Import</b> and keep the
          cards that matter. Then choose them here. The new chat gets a short starter pack and a quiz, so you can see what arrived. If the whole chat still fits into the new one, pasting all of it loses less.</p>
        {code && <div className="box">
          <h3>The starter pack is ready</h3>
          <p>In a new chat with your connected AI, paste this line. The code works for one of your AIs, for 24 hours, and is shown only now.</p>
          <Copy label="Line for the new chat" text={`Continue an earlier chat: call Atoll's start_handoff with the code ${code}`} />
          <button className="second" onClick={() => setCode('')}>I pasted it</button>
        </div>}
        {!code && (live.length === 0 ? <p className="empty">There are no cards yet. Import the old chat first.</p>
          : <Form button={picked.length ? `Make a starter pack from ${picked.length} ${picked.length === 1 ? 'card' : 'cards'}` : 'Make the starter pack'} onSend={async () => {
            const made = await act<{ code: string }>('/api/handoffs', { goal, next_step: next, cards: picked.map(c => c.id), open: open.map(([a, b]) => [a.id, b.id]), summary, merged, chats: from?.chat && look ? [from.chat] : [] })
            setCode(made.code); setGoal(''); setNext(''); setSummary(''); setChosen(new Set()); setOpen([]); setMerged(false); onUsed(); await load()
          }}>
            {from && <p>These are words from the chat you imported. Change them until they are right.</p>}
            <Field label="What is the goal?" value={goal} onChange={setGoal} max={300} required />
            <Field label="What should happen next?" value={next} onChange={setNext} max={300} required />
            {from?.summary && <Field label="Summary by Adaption’s model" hint="It may be wrong. Read it, change it, or empty it. The pack says that the cards come first." value={summary} onChange={setSummary} max={2000} long />}
            {from?.chat && <label className="check"><input type="checkbox" checked={look} onChange={e => setLook(e.target.checked)} />
              <span>Let the new AI look things up in the old chat <small>It gets short exact quotes. This ends when you delete the text you kept, end this move, or after 7 days.</small></span></label>}
            <NoPasswords />
            <fieldset className="choose"><legend>Which cards go along?</legend>
              <button type="button" className="second" onClick={() => setChosen(new Set(live.filter(c => c.owner === me).map(c => c.id)))}>Choose all of mine</button>
              {open.map(([a, b]) => <p key={a.id + b.id}><b>? {a.subject}</b>: {a.value || a.text} or {b.value || b.text} <small>goes along as still open</small>{' '}
                <button type="button" className="link" onClick={() => setOpen(open.filter(x => x[0].id !== a.id || x[1].id !== b.id))}>Leave out</button></p>)}
              {live.map(c => <label key={c.id} className="check"><input type="checkbox" checked={chosen.has(c.id)} onChange={e => pick(c.id, e.target.checked)} />
                <span><b>{c.subject}</b>{c.value && `: ${c.value}`} <small>{c.shared ? c.in_force ? 'agreed' : 'shared' : 'only you'}</small></span></label>)}
            </fieldset>
          </Form>)}
        <Problem>{problem}</Problem>
      </section>
      {live.length > 1 && <Merge act={act} cards={live} onUse={(ids, pairs) => {
        setChosen(new Set(ids)); setOpen(pairs); setMerged(true); setCode(''); document.getElementById('h-move')?.scrollIntoView()
      }} />}
      {moves && moves.length > 0 && <section aria-labelledby="h-moves">
        <h2 id="h-moves">Your moves <span className="count">{moves.length}</span></h2>
        {moves.map(m => <One key={m.id} move={m} act={act} load={load} demo={demo} />)}
      </section>}
    </>
  )
}

const GROUPS: [Pair['kind'], string][] = [['disagree', 'They disagree'], ['both', 'In both'], ['first', 'Only in the first'], ['second', 'Only in the second']]
const said = (c: Brief) => c.value || c.text

/** Two chats side by side. A disagreement stays open unless the person picks. Nothing here changes a card. */
function Merge({ act, cards, onUse }: { act: Act; cards: Card[]; onUse: (ids: string[], open: [Brief, Brief][]) => void }) {
  const id = useId()
  const [sides, setSides] = useState<[Set<string>, Set<string>]>([new Set(), new Set()])
  const [pairs, setPairs] = useState<Pair[] | null>(null)
  const [picks, setPicks] = useState<Record<number, 'first' | 'second'>>({})
  const sources = [...new Set(cards.map(c => c.source).filter(Boolean))]
  const change = (side: 0 | 1, now: Set<string>) => { setSides(side ? [sides[0], now] : [now, sides[1]]); setPairs(null); setPicks({}) }
  const use = () => {
    const ids: string[] = [], open: [Brief, Brief][] = []
    pairs!.forEach((p, i) => {
      if (p.kind !== 'disagree') ids.push((p.first?.in_force ? p.first : p.second?.in_force ? p.second : p.first ?? p.second)!.id)
      else if (picks[i]) ids.push(p[picks[i]]!.id)
      else open.push([p.first!, p.second!])
    })
    onUse([...new Set(ids)], open)
  }
  return (
    <section aria-labelledby="h-merge">
      <h2 id="h-merge">Merge two chats</h2>
      <p>Lay the cards of two chats side by side, then make one starter pack from both. No card is changed, and only the team can agree a decision.</p>
      <Form button="Compare them" onSend={async () => {
        setPicks({}); setPairs((await act<{ pairs: Pair[] }>('/api/handoffs/compare', { first: [...sides[0]], second: [...sides[1]] })).pairs)
      }}>
        {([0, 1] as const).map(side => <details key={side}>
          <summary>{side ? 'Second' : 'First'} chat, {sides[side].size} {sides[side].size === 1 ? 'card' : 'cards'}</summary>
          <fieldset className="choose"><legend>Cards of the {side ? 'second' : 'first'} chat</legend>
            {sources.length > 0 && <div className="field"><label htmlFor={id + side}>Choose every card from</label>
              <select id={id + side} value="" onChange={e => change(side, new Set(cards.filter(c => c.source === e.target.value).map(c => c.id)))}>
                <option value="" disabled>Choose a source</option>{sources.map(s => <option key={s}>{s}</option>)}</select></div>}
            {cards.map(c => <label key={c.id} className="check"><input type="checkbox" checked={sides[side].has(c.id)} onChange={e => {
              const now = new Set(sides[side]); if (e.target.checked) now.add(c.id); else now.delete(c.id); change(side, now)
            }} /><span><b>{c.subject}</b>{c.value && `: ${c.value}`}</span></label>)}
          </fieldset>
        </details>)}
      </Form>
      {pairs && <div role="group" aria-label="The two chats side by side">
        {GROUPS.map(([kind, title]) => {
          const some = pairs.map((p, i) => [p, i] as const).filter(([p]) => p.kind === kind)
          return some.length > 0 && <div key={kind}><h3>{title} <span className="count">{some.length}</span></h3>
            <ul className="plain">{some.map(([p, i]) => <li key={i}>{kind === 'disagree'
              ? <fieldset className="choose"><legend><b>{p.first!.subject}</b></legend>
                {([['first', `First: ${said(p.first!)}`], ['second', `Second: ${said(p.second!)}`], [undefined, 'Leave it open']] as const).map(([value, label]) =>
                  <label key={label} className="check"><input type="radio" name={`${id}p${i}`} checked={picks[i] === value} onChange={() => {
                    const now = { ...picks }; if (value) now[i] = value; else delete now[i]; setPicks(now)
                  }} /><span>{label}{value && p[value]!.in_force && ' (agreed by the team)'}</span></label>)}</fieldset>
              : <><b>{(p.first ?? p.second)!.subject}</b>: {said((p.first ?? p.second)!)}</>}</li>)}</ul></div>
        })}
        <button type="button" onClick={use}>Use these for a starter pack</button>
      </div>}
    </section>
  )
}

function One({ move: m, act, load, demo }: { demo: boolean; move: Moved; act: Act; load: () => Promise<void> }) {
  const [said, setSaid] = useState<Record<string, string>>({})
  const last = m.scores.at(-1) ?? 0
  const passed = m.state === 'done' && last >= 0.8 * m.questions
  const state = m.state === 'open' ? '○ Waiting for the new chat' : m.state === 'running' ? `● ${m.agent ?? 'The new chat'} is answering` : passed ? '✓ Arrived' : '! Not enough arrived'
  return (
    <article className="card" id={'move-' + m.id} tabIndex={-1}>
      <h3>{m.goal}</h3>
      <p><b>{state}</b></p>
      {m.scores.length > 0 && <ol className="plain" aria-label="Score in each round">{m.scores.map((s, i) => <li key={i}>Round {i + 1}: <b>{s} of {m.questions}</b> right</li>)}</ol>}
      {m.scores.length > 0 && m.missing.length > 0 && <><p>{m.state === 'done' ? 'Still missing. Tell the new chat yourself:' : 'Missing so far:'}</p>
        <ul>{m.missing.map(q => <li key={q.id}>{q.question}</li>)}</ul></>}
      {demo && m.state === 'open' && <Form button="Let a simulated AI take it" onSend={async () => { await act(`/api/demo/take/${m.id}`); await load() }}>
        <p>Simulated: a script answers the quiz here, not a model. It leaves two answers out in the first round, so you see how Atoll finds what did not arrive.</p></Form>}
      <details><summary>Read the starter pack{m.state === 'done' ? '' : ', or do it by hand'}</summary>
        {m.private && <p className="careful"><b aria-hidden>! </b>It holds cards that only you can see. Paste it only where that is fine.</p>}
        <Copy label="Starter pack" text={m.pack} />
        {m.state !== 'done' && <Form button="Mark these answers" onSend={async () => { await act(`/api/handoffs/${m.id}/answer`, { round: m.round, answers: said }); setSaid({}); await load() }}>
          <p>Without a connected AI: paste the pack into the new chat, ask it these, and paste its answers. They are marked and not kept.</p>
          {m.missing.map(q => <Field key={q.id} label={q.question} value={said[q.id] ?? ''} onChange={v => setSaid({ ...said, [q.id]: v })} max={1000} />)}
        </Form>}
      </details>
      <Form button={m.state === 'done' ? 'Finish and delete the pack' : 'Stop and delete the pack'} tone={m.state === 'done' ? undefined : 'stop'}
        onSend={async () => { await act(`/api/handoffs/${m.id}/end`); await load() }} />
    </article>
  )
}
