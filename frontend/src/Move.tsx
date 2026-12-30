import { useEffect, useState } from 'react'
import { get, type Card } from './api'
import { message } from './Ask'
import { Copy, Field, Form, NoPasswords, Problem } from './ui'

type Act = <T>(path: string, body?: object) => Promise<T>
type Moved = {
  id: string; goal: string; state: 'open' | 'running' | 'done'; round: number; agent: string | null; pack: string; private: boolean
  questions: number; scores: number[]; missing: { id: string; question: string }[]
}

/** Moving a chat: choose what goes, hand it over, and watch how much of it arrived. */
export function Move({ act, tick, cards, me }: { act: Act; tick: number; cards: Card[]; me: string }) {
  const [moves, setMoves] = useState<Moved[] | null>(null)
  const [problem, setProblem] = useState('')
  const [goal, setGoal] = useState('')
  const [next, setNext] = useState('')
  const [chosen, setChosen] = useState<Set<string>>(new Set())
  const [code, setCode] = useState('')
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
          cards that matter. Then choose them here. The new chat gets a short starter pack and a quiz, so you can see what arrived.</p>
        {code && <div className="box">
          <h3>The starter pack is ready</h3>
          <p>In a new chat with your connected AI, paste this line. The code works for one of your AIs, for 24 hours, and is shown only now.</p>
          <Copy label="Line for the new chat" text={`Continue an earlier chat: call Atoll's start_handoff with the code ${code}`} />
          <button className="second" onClick={() => setCode('')}>I pasted it</button>
        </div>}
        {!code && (live.length === 0 ? <p className="empty">There are no cards yet. Import the old chat first.</p>
          : <Form button={picked.length ? `Make a starter pack from ${picked.length} ${picked.length === 1 ? 'card' : 'cards'}` : 'Make the starter pack'} onSend={async () => {
            const made = await act<{ code: string }>('/api/handoffs', { goal, next_step: next, cards: picked.map(c => c.id) })
            setCode(made.code); setGoal(''); setNext(''); setChosen(new Set()); await load()
          }}>
            <Field label="What is the goal?" value={goal} onChange={setGoal} max={300} required />
            <Field label="What should happen next?" value={next} onChange={setNext} max={300} required />
            <NoPasswords />
            <fieldset className="choose"><legend>Which cards go along?</legend>
              <button type="button" className="second" onClick={() => setChosen(new Set(live.filter(c => c.owner === me).map(c => c.id)))}>Choose all of mine</button>
              {live.map(c => <label key={c.id} className="check"><input type="checkbox" checked={chosen.has(c.id)} onChange={e => pick(c.id, e.target.checked)} />
                <span><b>{c.subject}</b>{c.value && `: ${c.value}`} <small>{c.shared ? c.in_force ? 'agreed' : 'shared' : 'only you'}</small></span></label>)}
            </fieldset>
          </Form>)}
        <Problem>{problem}</Problem>
      </section>
      {moves && moves.length > 0 && <section aria-labelledby="h-moves">
        <h2 id="h-moves">Your moves <span className="count">{moves.length}</span></h2>
        {moves.map(m => <One key={m.id} move={m} act={act} load={load} />)}
      </section>}
    </>
  )
}

function One({ move: m, act, load }: { move: Moved; act: Act; load: () => Promise<void> }) {
  const [said, setSaid] = useState<Record<string, string>>({})
  const last = m.scores.at(-1) ?? 0
  const passed = m.state === 'done' && last >= 0.8 * m.questions
  const state = m.state === 'open' ? '○ Waiting for the new chat' : m.state === 'running' ? `● ${m.agent ?? 'The new chat'} is answering` : passed ? '✓ Arrived' : '! Not enough arrived'
  return (
    <article className="card">
      <h3>{m.goal}</h3>
      <p><b>{state}</b></p>
      {m.scores.length > 0 && <ol className="plain" aria-label="Score in each round">{m.scores.map((s, i) => <li key={i}>Round {i + 1}: <b>{s} of {m.questions}</b> right</li>)}</ol>}
      {m.scores.length > 0 && m.missing.length > 0 && <><p>{m.state === 'done' ? 'Still missing. Tell the new chat yourself:' : 'Missing so far:'}</p>
        <ul>{m.missing.map(q => <li key={q.id}>{q.question}</li>)}</ul></>}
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
