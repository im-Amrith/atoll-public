import { Component, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { get, post, type Card, type Happened, type Ripple, type State } from '../api'
import type { Action } from '../Cards'
import { useFresh, useSlowly } from '../Ask'
import { Island } from './Island'
import { beats, moment, onward, type Past } from './replay.ts'
import { drafts, type Post } from '../Talk'
import { CrewNow } from '../Crew'
import { Slider } from './Slider'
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
export default function World({ state, onAct, onReplace, onPlan, onConnect, onList, onImport, onMove, onTalk, post: mail, replay }: {
  replay: number
  post: Post | null; onTalk: (id: string) => void
  onImport: (id: string) => void; onMove: (id: string) => void
  state: State; onAct: (action: Action, card: Card) => void; onReplace: (card: Card) => void; onPlan: () => void; onConnect: () => void; onList: () => void
}) {
  const [found, problem] = useFresh<{ ripples: Ripple[] }>('/api/ripples', state.now)
  const [port] = useFresh<Harbour>('/api/harbour', useSlowly(state.now, state.demo ? 5000 : 0))
  const ahead = useRef(0), [, again] = useState(0)
  const [film, setFilm] = useState<{ past: Past; beats: number[]; week: boolean } | null>(null), [wait, setWait] = useState(''), [playing, setPlaying] = useState(false), [speed, setSpeed] = useState(4), [jump, setJump] = useState(0)
  // the slider's clock: where it was, and when that was. Between two ticks it runs on by itself, so ships and light move evenly
  const reel = useRef({ at: 0, since: 0, speed: 0 }), clock = () => reel.current.at + (performance.now() - reel.current.since) * reel.current.speed
  const set = (at: number, pace: number) => { reel.current = { at, since: performance.now(), speed: pace } }
  useMemo(() => { ahead.current = state.now - Date.now() }, [state.now])
  time.now = film ? () => Math.min(film.past.to, clock()) : () => Date.now() + ahead.current
  time.speed = film ? (playing ? speed : 0) : 1
  useEffect(() => { const t = setInterval(() => again(n => n + 1), 1000); return () => { clearInterval(t); time.now = () => Date.now(); time.speed = 1 } }, [])
  useEffect(() => {
    if (!film || !playing) return
    const t = setInterval(() => {
      const at = clock(), to = document.hidden ? at : onward(film.beats, at, 1, film.past.to)
      if (at >= film.past.to) { set(film.past.to, 0); setPlaying(false) } else if (to - at > 1000) set(to, speed)
      again(n => n + 1)
    }, 200)
    return () => clearInterval(t)
  }, [film, playing, speed])
  async function open(week: boolean) {
    setWait('Loading…')
    try {
      const past = await get<Past>(`/api/replay?hours=${week ? 168 : 24}`), all = beats(past)
      set(past.from, 0); setFilm({ past, beats: all, week }); setPlaying(false); setJump(n => n + 1); setWait('')
    } catch (e) { setWait(`✕ The replay could not be loaded. ${e instanceof Error ? e.message : ''}`) }
  }
  useEffect(() => { if (replay) void open(false) }, [replay])
  const move = (at: number) => { set(at, playing ? speed : 0); setJump(n => n + 1) }
  const play = () => { if (!film) return; const at = time.now(), from = at >= film.past.to ? film.past.from : at; if (from !== at) setJump(n => n + 1); set(from, playing ? 0 : speed); setPlaying(!playing) }
  const live_ = () => { setFilm(null); setPlaying(false); setJump(n => n + 1) }
  // whole seconds, but never before an event that the slider already names
  const second = Math.max(Math.floor(time.now() / 1000) * 1000, film?.past.events.find(e => e.at <= time.now())?.at ?? 0)
  const live = useMemo(() => ({ ...state, now: Math.max(state.now, second) }), [state, second])
  const then = useMemo(() => (film ? moment(film.past, state, Math.max(film.past.from, second)) : null), [film, state, second])
  const ripples = found?.ripples ?? [], plan = film ? undefined : ripples.find(r => r.state === 'planned' && r.may_run && !r.paused)
  function act(what: string, id: string) {
    const card = state.cards.find(c => c.id === id)
    if (what === 'look') { const [who, look] = id.split(' '); return post(who === 'me' ? '/api/me/look' : `/api/agents/${who}/look`, { look: look || null }) }
    if (what === 'list') onList()
    else if (what === 'plan') onPlan()
    else if (what === 'talk') onTalk(id)
    else if (what === 'goon') return post(`/api/agents/${id}/go-on`)
    else if (what === 'remind') return post(`/api/agents/${id}/remind`)
    else if (what === 'import') onImport(id)
    else if (what === 'move') onMove(id)
    else if (card && what === 'replace') onReplace(card)
    else if (card) onAct(what as Action, card)
  }
  return <Safe onList={onList}>
    <Island letters={film || !mail ? 0 : mail.reminders.length + drafts(mail).length} harbour={then?.harbour ?? port ?? undefined} state={then?.state ?? live} ripples={then?.ripples ?? ripples} past={!!film} jump={jump} onAct={act}
      history={(kind, id) => get<{ events: Happened[] }>(`/api/history/${kind}/${id}${film ? `?until=${Math.floor(time.now())}` : ''}`).then(x => film ? x.events.filter(e => e.at >= film.past.from) : x.events)} />
    {film ? <Slider past={film.past} at={Math.floor(time.now())} problem={wait.startsWith('✕') ? wait : ''} playing={playing} speed={speed} week={film.week} onAt={move} onPlay={play} onSpeed={n => { set(time.now(), playing ? n : 0); setSpeed(n) }} onWeek={() => void open(!film.week)} onLive={live_} />
      : null}
    {!film && state.demo && <CrewNow onOpen={onPlan} />}
    {!film && <div className="over-note">
      {wait.startsWith('✕') && <p className="problem">{wait}</p>}
      {problem && <p className="problem">✕ Changes on their way could not be loaded. {problem}</p>}
      {plan && <p>{plan.card ? <><b>{plan.card.subject}</b> changed.</> : 'A decision changed.'} Nobody was told yet. <button onClick={onPlan}>See who must catch up</button></p>}
      {!film && !state.agents.some(a => a.state !== 'never' && a.state !== 'stopped') && !state.demo && <p>No AI is here yet. <button onClick={onConnect}>Connect an AI</button></p>}
      <button className="second open-replay" disabled={wait === 'Loading…'} onClick={() => void open(false)}>↺ Replay the day</button>
    </div>}
  </Safe>
}
