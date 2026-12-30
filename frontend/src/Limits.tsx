import { useState } from 'react'
import { message } from './Ask'
import { zone, type Agent, type Card, type Reopened } from './api'

type Act = (path: string, body?: object) => Promise<unknown>

/** An AI that a limit paused. Only its owner sees why, and lets it go on. */
export function Paused({ a, act, done, say }: { a: Agent; act: Act; done: () => unknown; say: (text: string) => void }) {
  const [wrong, setWrong] = useState('')
  if (!a.paused) return null
  return <div className="twice"><p><b>‖ Paused.</b> {a.mine ? `Atoll paused it: ${a.paused_why ?? 'a limit was reached'}. It can only read now.` : `It waits for ${a.owner}.`}</p>
    {a.mine && <button onClick={() => void act(`/api/agents/${a.id}/go-on`).then(() => { say(`${a.name} goes on.`); done() }, e => setWrong(message(e)))}>Let {a.name} go on</button>}
    {wrong && <p className="problem" role="alert">✕ {wrong}</p>}</div>
}

/** What this AI is for, and how much it may do. Only its owner sees this. */
export function Limits({ a, act, done }: { a: Agent; act: Act; done: () => unknown }) {
  const [goal, setGoal] = useState(a.goal ?? ''), [budget, setBudget] = useState(a.budget ? String(a.budget) : ''), [said, setSaid] = useState('')
  const save = async () => { try { await act(`/api/agents/${a.id}/limits`, { goal, budget: budget ? Number(budget) : null, zone: zone() }); setSaid('✓ Saved'); done() } catch (e) { setSaid('✕ ' + message(e)) } }
  return <details className="limits"><summary>Goal and daily limit{a.goal || a.budget ? ' ✓' : ''}</summary>
    <form onSubmit={e => { e.preventDefault(); void save() }}>
      <label htmlFor={'goal-' + a.id}>Its goal, in one line</label><input id={'goal-' + a.id} value={goal} maxLength={200} onChange={e => setGoal(e.target.value)} placeholder="Build the login page" />
      <small>After three tasks in a row that have nothing to do with it, the AI is paused and you are asked. Atoll compares words, so it can be wrong.</small>
      <label htmlFor={'budget-' + a.id}>Tool calls a day</label><input id={'budget-' + a.id} type="number" min={1} max={100000} value={budget} onChange={e => setBudget(e.target.value)} placeholder="No limit" />
      <small>These are calls to Atoll, not to the AI’s other tools. Over it, the AI is paused.</small>
      <button>Save the limits</button> <span role="status">{said}</span></form></details>
}

/** A decision stays in force, but a fact behind it changed. A person looks again. */
export function Changed({ list, cards, act, onReplace, done, say }: { say: (text: string) => void; list: Reopened[]; cards: Card[]; act: Act; onReplace: (card: Card) => void; done: () => unknown }) {
  const [wrong, setWrong] = useState('')
  return <>{list.map(x => {
    const card = cards.find(c => c.id === x.card_id)
    return card && <div key={x.card_id + x.fact_id} className="box reopened"><h3>? The reason for “{card.subject}: {card.value || card.text}” changed</h3>
      <p>It relies on {x.how === 'deleted' ? 'something that its owner deleted.' : `“${x.fact}”`} {x.how === 'deleted' ? '' : x.how === 'dropped' ? 'Somebody dropped that.' : `A newer fact says: “${x.now}”`} The decision stays in force until a person changes it.</p>
      <p className="act"><button onClick={() => void act(`/api/cards/${x.card_id}/still-holds`, { fact: x.fact_id }).then(() => { say(`You said that “${card.subject}” still holds.`); done() }, e => setWrong(message(e)))}>It still holds</button>
        <button className="second" onClick={() => onReplace(card)}>Propose another choice</button></p></div>
  })}{wrong && <p className="problem" role="alert">✕ {wrong}</p>}</>
}
