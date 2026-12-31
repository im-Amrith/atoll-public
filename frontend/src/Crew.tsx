import { createContext, useContext, useEffect, useState } from 'react'
import { message, useFresh } from './Ask'
import type { State } from './api'

type Act = <T>(path: string, body?: object) => Promise<T>
export type Step = { id: string; agent: string; agent_id: string; kind: string; why: string; said: string; ok: boolean; at: number }
export type Run = {
  id: string; part: string; item: string; ripple: string; agent_id: string; agent: string; file: string | null; state: 'working' | 'person' | 'done' | 'stopped'; by: 'agents' | 'script' | 'code'
  note: string; reason: string; queued: boolean; tries: number; calls: number; before: string | null; after: string | null; waits: boolean; started_at: number; ended_at: number | null; steps: Step[]
}
export type Crew = { on: boolean; why_off: string; model: string; files: { id: string; name: string; about: string; agent_id: string; agent: string; text: string }[]; runs: Run[] }

export const CrewContext = createContext<Crew | null>(null)
export const useCrew = () => useContext(CrewContext)

/** Asks for the crew's work again whenever something happened. Only a demo copy has a crew. */
export function CrewOf({ state, children }: { state: State; children: React.ReactNode }) {
  const [again, setAgain] = useState(0), [crew] = useFresh<Crew>('/api/crew', state.now + again)
  const busy = !!crew?.runs.some(r => r.state === 'working')
  useEffect(() => { // waiting in the queue is no event, so look again now and then
    if (!busy) return
    const timer = setInterval(() => { if (!document.hidden) setAgain(n => n + 1) }, 5000)
    return () => clearInterval(timer)
  }, [busy])
  return <CrewContext value={crew}>{children}</CrewContext>
}

// what each step is called. The tools have the names that the AI calls them by
const KIND: Record<string, [string, string, string?]> = {
  get_brief: ['✉', 'Read its brief', 'get_brief'], found: ['🔍', 'Found what is out of date'], plan: ['☰', 'Made a plan'], edit_file: ['✎', 'Changed its file', 'edit_file'],
  find_decision: ['?', 'Looked up a decision', 'find_decision'], try_action: ['⚠', 'Checked a risky step', 'try_action'], ask_agent: ['→', 'Asked another agent', 'ask_agent'], reply: ['←', 'Got an answer', 'reply'],
  ask_person: ['✋', 'Asked a person'], looked: ['🔍', 'Looked at a card'], critic_code: ['⚖', 'Critic, plain code'], critic_model: ['⚖', 'Critic, AI model'], confirm_change: ['✓', 'Confirmed', 'confirm_change'],
  model_failed: ['↻', 'The AI model failed'], script: ['⚙', 'Simulated: a script finished this'], undo: ['↶', 'Put its file back'], again: ['↻', 'Started again'],
}
const word = (s: Step) => { const [, name] = KIND[s.kind] ?? ['·', s.kind]; return s.ok ? name : s.kind.startsWith('critic') ? `${name}: refused` : s.kind === 'try_action' ? 'Checked a risky step: ask a person first' : s.kind === 'confirm_change' ? 'Atoll did not accept it' : name }

export const Label = ({ run }: { run: Run }) => run.by === 'script' ? <span className="tag sim">⚙ Simulated</span> : run.by === 'code' ? <span className="tag">Plain code</span> : <span className="tag real-ai">● Real AI agent, made-up team</span>
const stand = (r: Run) => r.state === 'done' ? '✓ Confirmed' : r.waits ? '✋ Needs a person' : r.state === 'person' ? '↷ Went on without it' : r.state === 'stopped' ? '❚❚ Stopped' : r.queued ? '⏳ Waits for the AI model' : '… Working'

export const kindOf = (crew: Crew | null, state: State, id: string) => state.demo?.own.includes(id) ? 'The AI you connected.' : crew?.on && crew.files.some(f => f.agent_id === id) ? 'Real AI agent, made-up team.' : 'Simulated.'
/** What kind of AI this is, in a demo copy. */
export const Kind = ({ state, id }: { state: State; id: string }) => <b>{kindOf(useCrew(), state, id)} </b>

/** Line by line: what was taken out and what came in. */
export function changes(a: string, b: string): ['' | '-' | '+', string][] {
  const x = a.replace(/\n$/, '').split('\n'), y = b.replace(/\n$/, '').split('\n'), n = x.length, m = y.length
  const t = Array.from({ length: n + 1 }, () => new Array<number>(m + 1).fill(0))
  for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--) t[i][j] = x[i] === y[j] ? t[i + 1][j + 1] + 1 : Math.max(t[i + 1][j], t[i][j + 1])
  const out: ['' | '-' | '+', string][] = []
  let i = 0, j = 0
  while (i < n || j < m) {
    if (i < n && j < m && x[i] === y[j]) { out.push(['', x[i]]); i++; j++ }
    else if (i < n && (j === m || t[i + 1][j] >= t[i][j + 1])) out.push(['-', x[i++]])
    else out.push(['+', y[j++]])
  }
  return out
}

export function FileChange({ run }: { run: Run }) {
  const [whole, setWhole] = useState(false)
  if (run.before === null || run.after === null || !run.file) return null
  if (run.before === run.after) return <p className="empty">{run.file} was not changed.</p>
  const lines = changes(run.before, run.after), near = lines.map((_, i) => lines.slice(Math.max(0, i - 1), i + 2).some(l => l[0]))
  return <details className="file" open><summary>{run.file}: before and after{run.state !== 'done' && ' (not confirmed)'}</summary>
    <pre tabIndex={0} aria-label={`Changes in ${run.file}`}>{lines.map(([mark, line], i) => whole || near[i]
      ? <span key={i} className={mark === '-' ? 'out' : mark === '+' ? 'in' : ''}><i aria-label={mark === '-' ? 'before' : mark === '+' ? 'after' : undefined}>{mark || ' '}</i>{line}{'\n'}</span>
      : i > 0 && !near[i - 1] ? null : <span key={i} className="skip">⋯{'\n'}</span>)}</pre>
    <button className="link" onClick={() => setWhole(!whole)}>{whole ? 'Only the changed lines' : 'The whole file'}</button></details>
}

export function Steps({ run }: { run: Run }) {
  return <ol className="steps">{run.steps.map(s => <li key={s.id} className={s.ok ? '' : 'no'}>
    <details open={!s.ok || s.kind === 'plan' || s.kind === 'ask_agent' || s.agent_id !== run.agent_id}><summary><span aria-hidden>{(KIND[s.kind] ?? ['·'])[0]} </span><b>{s.agent_id !== run.agent_id ? `${s.agent} answered` : word(s)}</b>{KIND[s.kind]?.[2] && <code>{KIND[s.kind][2]}</code>}<small>{s.why}</small></summary>
      {s.said && <p>{s.said}</p>}</details></li>)}</ol>
}

/** One agent's work on one change. */
export function Work({ run, act, say, reload, title = true }: { run: Run; act?: Act; say?: (words: string) => void; reload?: () => Promise<void>; title?: boolean }) {
  const [busy, setBusy] = useState(false)
  async function send(path: string, words: string) {
    setBusy(true)
    try { await act!(path, {}); say?.(words) } catch (error) { say?.(message(error)) }
    await reload?.()
    setBusy(false)
  }
  return <article className={`work ${run.state}`}>
    {title && <h3>{run.agent}<small>{run.file ?? 'a card'}</small></h3>}
    <p className="row"><Label run={run} /><span className="tag">{stand(run)}</span></p>
    {run.waits && <div className="against"><p><b>It needs a person.</b> {run.reason}</p>
      {act && <div className="actions"><button disabled={busy} onClick={() => send(`/api/crew/${run.id}/again`, `${run.agent} tries again.`)}>Let it try again</button>
        <button className="second" disabled={busy} onClick={() => send(`/api/changes/${run.part}/skip`, `Going on without ${run.agent}.`)}>Go on without it</button></div>}</div>}
    <Steps run={run} />
    <FileChange run={run} />
  </article>
}

/** On the page of changes: every agent next to each other. */
export function CrewBoard({ act, say, reload }: { act: Act; say: (words: string) => void; reload: () => Promise<void> }) {
  const crew = useCrew()
  if (!crew) return null
  const newest = crew.runs.filter(r => r.ripple === crew.runs[0].ripple)
  return <section aria-labelledby="h-crew" className="crew">
    <h2 id="h-crew">What the agents did</h2>
    <p>{crew.on ? <>Each agent keeps one small made-up file. A real AI model ({crew.model}) reads, plans and writes, with the same Atoll tools as any other AI. The Critic checks every file. No agent can confirm work that failed the check, or that plain code cannot check. Nothing they write is ever run.</>
      : <><b>No AI model works here now.</b> {crew.why_off} A script finishes the work, and it is labelled “Simulated”.</>}</p>
    {newest.length ? <div className="works">{[...newest].reverse().map(r => <Work key={r.id} run={r} act={act} say={say} reload={reload} />)}</div>
      : <div className="works">{crew.files.map(f => <article key={f.id} className="work"><h3>{f.agent}<small>{f.name}</small></h3><p className="empty">Nothing to do yet. It keeps {f.about}.</p>
        <details className="file"><summary>{f.name}</summary><pre tabIndex={0}>{f.text}</pre></details></article>)}</div>}
  </section>
}

/** Over the island: what each agent is really doing now. */
export function CrewNow({ onOpen }: { onOpen: () => void }) {
  const crew = useCrew(), first = crew?.runs[0]
  if (!crew || !first) return null
  const runs = crew.runs.filter(r => r.ripple === first.ripple && r.steps.length > 0)
  if (!runs.length) return null
  return <section className="crew-now" aria-label="What the agents do now">
    <h2>{runs.some(r => r.by === 'agents') ? 'Real AI agents, made-up team' : 'Simulated: no AI model works here now'}</h2>
    <ul>{[...runs].reverse().map(r => { const s = r.steps[r.steps.length - 1]; return <li key={r.id} className={r.waits ? 'waits' : r.state}><b>{r.agent}</b> <span className="mark">{r.waits ? '✋' : r.state === 'done' ? '✓' : '…'}</span>
      <span>{word(s)}{KIND[s.kind]?.[2] && r.state !== 'done' && <> <code>{KIND[s.kind][2]}</code></>}{r.by === 'script' && ' (simulated)'}</span><small>{r.waits ? r.reason : r.queued ? '⏳ Waits for its turn with the AI model. Other visitors use it too.' : s.why}</small></li> })}</ul>
    <button className="link" onClick={onOpen}>See every step and the files</button>
  </section>
}

/** In the panel of one AI on the island. */
export function AgentWork({ agent, onAll }: { agent: string; onAll: () => void }) {
  const crew = useCrew(), file = crew?.files.find(f => f.agent_id === agent), run = crew?.runs.find(r => r.agent_id === agent)
  if (!crew || !file && !run) return null
  return <section><h3>Its work</h3>
    {run ? <><Work run={run} title={false} /><button className="link" onClick={onAll}>All agents next to each other</button></>
      : <><p>It keeps <b>{file!.name}</b>: {file!.about}. {crew.on ? 'When a decision changes, a real AI model does the work here.' : `${crew.why_off} A script would do the work here.`}</p><details className="file"><summary>{file!.name}</summary><pre tabIndex={0}>{file!.text}</pre></details></>}</section>
}
