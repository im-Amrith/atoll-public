import { Component, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { get, post, type Card, type Happened, type Ripple, type State } from '../api'
import type { Action } from '../Cards'
import { useFresh } from '../Ask'
import { Island } from './Island'
import type { Harbour } from './ships.ts'
import { time } from './time'

/** Without 3D the page still works: the list has everything. */
export class Safe extends Component<{ onList: () => void; children: ReactNode }, { broken: boolean }> {
  state = { broken: false }
  static getDerivedStateFromError() { return { broken: true } }
  render() {
    return this.state.broken ? <div className="nothing"><p><b>The island could not open in this browser.</b> The list shows everything that is on it.</p>
      <button onClick={this.props.onList}>Open the list</button></div> : this.props.children
  }
}

/** The island with the team's real state. It only draws what the server gave this viewer. */
export default function World({ state, onAct, onReplace, onPlan, onConnect, onList, onImport, onMove }: {
  onImport: (id: string) => void; onMove: (id: string) => void
  state: State; onAct: (action: Action, card: Card) => void; onReplace: (card: Card) => void; onPlan: () => void; onConnect: () => void; onList: () => void
}) {
  const [found, problem] = useFresh<{ ripples: Ripple[] }>('/api/ripples', state.now)
  const [port] = useFresh<Harbour>('/api/harbour', state.now)
  const ahead = useRef(0), [, again] = useState(0)
  useMemo(() => { ahead.current = state.now - Date.now(); time.now = () => Date.now() + ahead.current }, [state.now])
  useEffect(() => { const t = setInterval(() => again(n => n + 1), 1000); return () => { clearInterval(t); time.now = () => Date.now() } }, [])
  const second = Math.floor(time.now() / 1000) * 1000
  const live = useMemo(() => ({ ...state, now: Math.max(state.now, second) }), [state, second])
  const ripples = found?.ripples ?? [], plan = ripples.find(r => r.state === 'planned' && r.may_run && !r.paused)
  function act(what: string, id: string) {
    const card = state.cards.find(c => c.id === id)
    if (what === 'look') { const [who, look] = id.split(' '); return post(who === 'me' ? '/api/me/look' : `/api/agents/${who}/look`, { look: look || null }) }
    if (what === 'list') onList()
    else if (what === 'plan') onPlan()
    else if (what === 'import') onImport(id)
    else if (what === 'move') onMove(id)
    else if (card && what === 'replace') onReplace(card)
    else if (card) onAct(what as Action, card)
  }
  return <Safe onList={onList}>
    <Island harbour={port ?? undefined} state={live} ripples={ripples} onAct={act} history={(kind, id) => get<{ events: Happened[] }>(`/api/history/${kind}/${id}`).then(x => x.events)} />
    <div className="over-note">
      {problem && <p className="problem">✕ Changes on their way could not be loaded. {problem}</p>}
      {plan && <p>{plan.card ? <><b>{plan.card.subject}</b> changed.</> : 'A decision changed.'} Nobody was told yet. <button onClick={onPlan}>See who must catch up</button></p>}
      {!state.agents.some(a => a.state !== 'never' && a.state !== 'stopped') && <p>No AI is here yet. <button onClick={onConnect}>Connect an AI</button></p>}
    </div>
  </Safe>
}
