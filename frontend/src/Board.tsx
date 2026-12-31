import { lazy, Suspense, useEffect, useRef, useState } from 'react'
import { CrewBoard, CrewOf, Kind } from './Crew'
import { DemoBar, hadDemo } from './Demo'
import { get, newKey, post, Refused, type Agent, type Card, type Happened, type State, type ToMove } from './api'
import { useFresh, message, useSlowly } from './Ask'
import { Looks } from './Looks'
import { drafts, Talk, type Post } from './Talk'
import { Changed, Limits, Paused } from './Limits'
import { Pull } from './Pull'
import { Twice } from './Twice'
import { Ask, Monday, OnlyTheyKnow, SameSubjects } from './Ask'
import { ActDialog, CardItem, WriteDialog, type Action } from './Cards'
import { Imports } from './Import'
import { Move } from './Move'
import { DoubtList, Ripples } from './Ripple'
import { ConnectDialog, Helper, InviteDialog, OwnAi, PinDialog, SureDialog } from './People'
import { Dialog } from './ui'
import { Face, Icon, Mark } from './Icons'
import { PEOPLE, PETS } from './faces'
import { byArrival, models, present } from './world/story'

const STATE: Record<Agent['state'], [string, string]> = {
  never: ['○', 'Not connected yet'], active: ['●', 'Active'], asleep: ['☾', 'Asleep'],
  ended: ['◌', 'Finished its session'], stopped: ['✕', 'Disconnected'],
}
const DOING: Record<string, string> = {
  started: 'started a session', working: 'is working on a message', using_tool: 'used a tool',
  waiting: 'finished its turn', ended: 'ended its session', reading: 'read the team’s decisions',
}

export function when(at: number, now: number) {
  const minutes = Math.floor((now - at) / 60_000)
  if (minutes < 1) return 'just now'
  if (minutes < 60) return `${minutes} min ago`
  if (minutes < 24 * 60) return `${Math.floor(minutes / 60)} h ago`
  return new Date(at).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })
}

export function sentence(e: Happened): string {
  const about = e.subject ? `“${e.subject}”` : e.card_id ? 'a deleted card' : ''
  switch (e.kind) {
    case 'card_added': return `${e.by} added a private card, ${about}`
    case 'card_shared': return `${e.by} shared ${about}`
    case 'card_edited': return `${e.by} edited ${about}`
    case 'card_agreed': return `${e.by} agreed ${about}`
    case 'card_replaced': return `${e.by} replaced the earlier ${about}`
    case 'card_objected': return `${e.by} objected to ${about}`
    case 'card_kept': return `${e.by} settled the objection and kept ${about}`
    case 'card_dropped': return `${e.by} dropped ${about}`
    case 'card_deleted': return `${e.by} deleted a card`
    case 'clash': return `Two cards disagree about ${about}`
    case 'activity': return `${e.by} ${DOING[e.detail ?? ''] ?? 'was active'}`
    case 'task_changed': return `${e.by} ${e.detail === 'done' ? 'finished its task' : e.detail === 'blocked' ? 'needs a person' : 'started a task'}`
    case 'link_added': return e.card_id ? `${e.by} added what ${about} relies on` : `${e.by} added what its task relies on`
    case 'team_created': return `${e.by} started the team`
    case 'invite_made': return `${e.by} made an invite`
    case 'person_joined': return `${e.person} joined`
    case 'person_returned': return `${e.person} came back with a new key`
    case 'handoff_made': return 'You made a starter pack for a new chat'
    case 'handoff_started': return `${e.by} started with your starter pack`
    case 'handoff_done': return `Your chat was moved: ${e.detail} right`
    case 'handoff_ended': return 'You deleted a starter pack'
    case 'helper_on': return `${e.by} turned on the hosted model for the team`
    case 'helper_off': return `${e.by} turned off the hosted model for the team`
    case 'helper_private_on': return 'You allowed the hosted model to read your private cards and imports'
    case 'helper_private_off': return 'You kept your private cards and imports from the hosted model'
    case 'person_left': return `${e.by} removed ${e.person}`
    case 'key_replaced': return `${e.by} cancelled ${e.person}’s old key`
    case 'agent_added': return `${e.by} added the AI ${e.agent}`
    case 'agent_connected': return `${e.agent} connected`
    case 'agent_stopped': return `${e.by} disconnected ${e.agent}`
    case 'agent_left_off': return `${e.by} left ${e.agent} disconnected`
    case 'message_sent': return `${e.by} ${e.detail === 'reply' ? 'answered' : 'asked'} ${e.agent ?? 'another AI'}${e.detail === 'reply' ? '' : ' something'}`
    case 'message_draft': return `${e.by} wrote a draft for ${e.agent ?? 'another AI'}. It waits for you`
    case 'message_deleted': return 'You deleted the words of a message'
    case 'standin_answered': return `${e.agent}’s stand-in ${e.detail === 'found' ? 'answered from shared cards' : 'found nothing shared that answers'}`
    case 'pull_checked': return `${e.by} checked a pull request`
    case 'pull_check_shared': return `${e.by} shared the check of a pull request`
    case 'pull_check_deleted': return `${e.by} deleted the check of a pull request`
    case 'crew_started': return `${e.by} started to bring its file in line`
    case 'crew_step': return `${e.by} ${{ get_brief: 'read its brief', found: 'found what is out of date', plan: 'made a plan', edit_file: 'wrote a new version of its file', find_decision: 'looked up a decision', try_action: 'checked a risky step', ask_agent: 'asked another agent',
      reply: 'answered another agent', ask_person: 'asked a person', looked: 'looked at a card', critic_code: 'had its file checked by plain code', critic_model: 'had its file checked by the Critic', confirm_change: 'sent its confirmation', model_failed: 'got no good answer from the AI model',
      script: 'was finished by a script (simulated)', undo: 'put its file back' }[e.detail ?? ''] ?? 'worked on its file'}`
    case 'crew_ended': return e.detail === 'person' ? `${e.by} needs a person` : e.detail === 'done' ? `${e.by} finished its file` : `${e.by} stopped`
    case 'crew_again': return `${e.by} let ${e.agent} try again`
    case 'file_changed': return `${e.by} saved its file`
    case 'agent_paused': return `${e.agent} was paused and waits for its person`
    case 'agent_goes_on': return `${e.by} let ${e.agent} go on`
    case 'agent_limits': return `${e.by} set the goal or daily limit of ${e.agent}`
    case 'reason_changed': return `The reason for ${about} changed. It stays in force`
    case 'reason_kept': return `${e.by} said that ${about} still holds`
    case 'clash_over': return `Two cards about ${about} no longer disagree`
    case 'step_tried': return `${e.by} tried a step first: ${e.detail === 'stop' ? 'stop, it goes against' : 'ask, it seems to touch'} “${e.subject ?? 'a card'}”`
    case 'same_work': return `${e.agent} and another AI seem to do the same work`
    case 'not_same_work': return `${e.by} said that two tasks are not the same work`
    case 'person_reminded': return `${e.by} reminded you that ${e.agent} waits`
    case 'look_changed': return `${e.by} chose ${e.detail ? 'another character' : 'no character'} for ${e.agent ?? 'themselves'}`
    case 'agent_sharing': return `${e.by} ${e.detail === 'on' ? 'let' : 'stopped letting'} ${e.agent} share directly`
    case 'subjects_joined': return `${e.by} joined the subjects ${about} and “${e.other}”`
    case 'subjects_kept_apart': return `${e.by} said that ${about} and “${e.other}” are different`
    case 'join_undone': return `${e.by} separated ${about} and “${e.other}” again`
    case 'kept_apart_undone': return `${e.by} took back that ${about} and “${e.other}” are different`
    case 'import_started': return `${e.by} started an import`
    case 'import_read': return 'Your import was read and waits for your review'
    case 'import_failed': return 'Your import did not work'
    case 'import_finished': return `${e.by} finished an import`
    case 'link_refused': return `${e.by} said that ${about || 'a task'} does not rely on “${e.other}”`
    case 'clash_confirmed': return `${e.by} said that ${about} and “${e.other}” disagree`
    case 'clash_reopened': return `${about} was edited, so what was said about it and “${e.other}” no longer counts`
    case 'clash_denied': return `${e.by} said that ${about} and “${e.other}” can both be true`
    case 'ripple_opened': return `The change to ${about} needs a plan`
    case 'ripple_told': return `${e.by} told the AIs about the change to ${about}`
    case 'ripple_paused': return `The change to ${about} is on hold`
    case 'ripple_resumed': return `The change to ${about} goes on`
    case 'ripple_turned_back': return `The change to ${about} was turned back`
    case 'ripple_done': return `The change to ${about} is finished`
    case 'change_told': return `${e.agent ?? e.person ?? 'Someone'} was told about a change`
    case 'change_seen': return `${e.agent ?? e.person ?? e.by} has seen a change`
    case 'change_confirmed': return `${e.agent ?? e.person ?? e.by} caught up with a change`
    case 'change_ended': return e.detail === 'skipped' ? `${e.by} went on without waiting for ${e.agent ?? e.person ?? 'someone'}` : 'A part of a change is no longer needed'
    case 'card_restored': return `${about} is in force again`
    default: return `${e.by} changed something`
  }
}

type Open =
  | { kind: 'act'; action: Action; card: Card } | { kind: 'write'; replaces?: Card; edit?: Card; explains?: Card } | { kind: 'knows'; id: string; name: string }
  | { kind: 'connect'; again?: Agent } | { kind: 'own' } | { kind: 'invite' } | { kind: 'again'; id: string; name: string }
  | { kind: 'remove'; id: string; name: string } | { kind: 'stop'; agent: Agent } | { kind: 'team' }

type View = 'island' | 'board' | 'ripple' | 'week' | 'import' | 'move' | 'talk' | 'pull'
const VIEWS: [View, string][] = [['island', 'Island'], ['board', 'List'], ['ripple', 'Changes'], ['week', 'Monday list'], ['import', 'Import'], ['move', 'Move a chat'], ['talk', 'Messages'], ['pull', 'Check a pull request']]
const GROUPS: View[][] = [['island', 'board', 'ripple', 'week'], ['import', 'move'], ['talk', 'pull']]

// three.js and the models are loaded only when the island opens
const World = lazy(() => import('./world/World'))
/** The island on a wide screen, the list on a phone, or whichever of the two this person opened last. */
const first = (): View => {
  try {
    const last = localStorage.getItem('atoll-view')
    if (last === 'island' || last === 'board') return last
  } catch { /* storage is turned off */ }
  return matchMedia('(min-width: 60rem)').matches ? 'island' : 'board'
}

type Shown = { state: State; reload: () => Promise<void>; offline: string }
export const Board = (props: Shown) => props.state.demo ? <CrewOf state={props.state}><Page {...props} /></CrewOf> : <Page {...props} />

function Page({ state, reload, offline }: Shown) {
  const [open, setOpen] = useState<Open | null>(null)
  const [view, setView] = useState<View>(state.demo ? 'island' : first)
  const [replay, setReplay] = useState(0) // the guide asks the island to play the night
  const [fromIsland, setFromIsland] = useState(false)
  const [letters, lost] = useFresh<Post>('/api/messages', useSlowly(state.now, state.demo ? 5000 : 0)), letterCount = drafts(letters).length + (letters?.reminders.length ?? 0)
  const [ship, setShip] = useState('') // the import or the move that was opened from the island
  const go = (v: View) => {
    setView(v); setNote(''); setFromIsland(false); setShip('')
    if (v === 'island' || v === 'board') try { localStorage.setItem('atoll-view', v) } catch { /* storage is turned off */ }
  }
  const [moving, setMoving] = useState<ToMove | null>(null) // from an import that was just finished
  const [askPin, setAskPin] = useState(false)
  const unanswered = useRef(new Map<string, string>())
  const pinAnswer = useRef<(ok: boolean) => void>(() => {})
  const [log, setLog] = useState<'' | 'checking' | 'intact' | 'broken' | 'failed'>('')
  const [note, setNote] = useState('')
  const noteAt = useRef<HTMLParagraphElement>(null), said = useRef({ note: '', at: 0 })
  useEffect(() => { // the button that was pressed is gone, so keyboard and screen reader continue at what happened
    if (note !== said.current.note) said.current = { note, at: Date.now() }
    const lost = !document.activeElement || document.activeElement === document.body
    if (note && lost && Date.now() - said.current.at < 4000) noteAt.current?.focus({ preventScroll: true })
  }) // after every change, because the button often goes a moment later than the note comes

  /**
   * Sends one action. Asks for the PIN when the server wants it, then sends the same request again.
   * If the answer got lost, sending the same thing again uses the same key, so it cannot act twice.
   */
  async function act<T>(path: string, body: object = {}): Promise<T> {
    const what = path + JSON.stringify(body)
    const key = unanswered.current.get(what) ?? newKey()
    unanswered.current.set(what, key)
    const send = async () => {
      try {
        const answer = await post<T>(path, body, key)
        unanswered.current.delete(what)
        return answer
      } catch (error) {
        if (error instanceof Refused && error.status >= 400 && error.status < 500) unanswered.current.delete(what)
        if (error instanceof Refused && error.status === 401) void reload() // the sign-in or the demo copy ended
        throw error
      }
    }
    try {
      return await send()
    } catch (error) {
      if (!(error instanceof Refused) || error.code !== 'pin_needed') throw error
      const ok = await new Promise<boolean>(resolve => { pinAnswer.current = resolve; setAskPin(true) })
      setAskPin(false)
      if (!ok) throw new Refused(0, 'no_pin', 'Nothing was changed, because no PIN was entered.')
      return await send()
    }
  }
  const done = (said = '', page?: View) => { setOpen(null); setNote(said); if (page) { setFromIsland(view === 'island'); setView(page) } void reload() }

  async function checkLog() {
    setLog('checking')
    try {
      setLog((await get<{ intact: boolean }>('/api/log/check')).intact ? 'intact' : 'broken')
    } catch {
      setLog('failed')
    }
  }

  const cards = state.cards
  // An answer is looked up again only while the list is open, and only after a card changed
  const asked = useRef(''), version = cards.map(c => c.version + c.status).join()
  if (view === 'board') asked.current = version
  const live = (c: Card) => ['proposed', 'agreed', 'disputed'].includes(c.status)
  const disputed = cards.filter(c => c.shared && c.status === 'disputed')
  const proposed = cards.filter(c => c.shared && c.type === 'decision' && c.status === 'proposed')
  const others = cards.filter(c => c.shared && c.type !== 'decision' && live(c))
  const mine = cards.filter(c => !c.shared && live(c))
  const force = cards.filter(c => c.in_force && c.status === 'agreed')
  const contested = cards.filter(c => c.in_force && c.status === 'disputed').length
  const past = cards.filter(c => !live(c))
  const stuck = state.agents.filter(a => a.task_state === 'blocked' && a.state === 'active')
  const cutOff = state.agents.filter(a => a.reconnect)
  const paused = state.agents.filter(a => a.paused && a.state !== 'stopped')
  const waiting = disputed.length + proposed.length + stuck.length + paused.length + (state.reopened?.length ?? 0)
  const animals = models(state.agents.filter(present).sort(byArrival), PETS), faces = models(state.people, PEOPLE)
  const list = (some: Card[], full?: boolean) => <ul className="cards">{some.map(c =>
    <CardItem key={c.id} card={c} full={full} now={state.now} onAct={(action, card) => setOpen({ kind: 'act', action, card })}
      onReplace={card => setOpen({ kind: 'write', replaces: card })} onEdit={card => setOpen({ kind: 'write', edit: card })} />)}</ul>

  return (
    <div className={view === 'island' ? 'board wide' : 'board'}>
      <header className="side">
        <div className="brand"><Mark /><div><h1>Atoll</h1><p>{state.team.name}</p></div></div>
        <nav aria-label="Pages">{GROUPS.map((group, i) => <div key={i} className="group">{group.map(v => <button key={v}
          aria-current={view === v ? 'page' : undefined} onClick={() => go(v)}><Icon name={v} /><span>{VIEWS.find(x => x[0] === v)![1]}{v === 'talk' && letterCount > 0 && ` (${letterCount})`}</span></button>)}</div>)}</nav>
        <div className="me">
          <Face kind="person" look={faces.get(state.me.id)} size={36} /><span>{state.me.name}</span>
          <button className="link" onClick={async () => { await post('/api/signout').then(() => hadDemo(false), e => setNote(message(e))); void reload() }}>{state.demo ? 'Leave the demo' : 'Sign out'}</button>
        </div>
      </header>
      <div className={`page p-${view}`}>
      {state.demo && <DemoBar state={state} view={view} act={act} reload={reload} go={go} say={setNote} onAgree={card => setOpen({ kind: 'act', action: 'agree', card })} onConnect={() => setOpen({ kind: 'own' })} onReplay={() => { go('island'); setReplay(n => n + 1) }} />}
      {offline && <p className="problem wide" role="alert">✕ {offline} What you see may be old.</p>}
      <p className="note" role="status" tabIndex={-1} ref={noteAt}>{note}</p>
      {cutOff.length > 0 && <section className="reconnect" aria-labelledby="h-again">
        <h2 id="h-again">Connect your AIs again</h2>
        <p>Your key was replaced, so {cutOff.length === 1 ? 'this AI was' : 'these AIs were'} disconnected in case someone else had
          the old key. Connect only {cutOff.length === 1 ? 'it if you know it' : 'the ones you know'}.</p>
        <ul className="plain">{cutOff.map(a => (
          <li key={a.id} className="row"><b>{a.name}</b><span className="actions">
            <button onClick={() => setOpen({ kind: 'connect', again: a })} aria-label={`Connect ${a.name} again`}>Connect again</button>
            <button className="link" aria-label={`Leave ${a.name} disconnected`} onClick={async () => {
              await act(`/api/agents/${a.id}/leave`).catch(error => setNote(error.message))
              void reload()
            }}>Leave disconnected</button></span></li>))}</ul>
      </section>}
      {!!state.reopened?.length && <Changed list={state.reopened} cards={cards} act={act} done={reload} say={setNote} onReplace={card => setOpen({ kind: 'write', replaces: card })} />}
      {view === 'island' && <main className="world"><Suspense fallback={<p role="status">Opening the island…</p>}><World replay={replay} state={state} onAct={(action, card) => setOpen({ kind: 'act', action, card })}
        onReplace={card => setOpen({ kind: 'write', replaces: card })} onPlan={() => { setFromIsland(true); setView('ripple') }} onConnect={() => setOpen({ kind: 'connect' })} onList={() => go('board')}
        onImport={id => { setShip(id); setView('import') }} onMove={id => { setShip(id); setView('move') }} post={letters} onTalk={id => { setShip(id); setView('talk') }} /></Suspense></main>}
      {view === 'pull' && state.demo && <main><section aria-labelledby="h-nopull"><h2 id="h-nopull">Check a pull request</h2>
        <p>In a real team, Atoll reads a pull request on GitHub and names the lines that go against a decision. <b>This is switched off in the demo</b>, because it would reach real projects.</p></section></main>}
      {view === 'pull' && !state.demo && <main><Pull act={act} tick={state.now} now={state.now} say={setNote} helper={!!state.helper?.on} /></main>}
      {view === 'talk' && <main><Talk post={letters} problem={lost} act={act} now={state.now} reload={reload} say={setNote} first={ship} /></main>}
      {view === 'week' && <main><Monday list={list} tick={state.now} /></main>}
      {view === 'ripple' && <main>{state.demo && <CrewBoard act={act} say={setNote} reload={reload} />}<Ripples act={act} tick={state.now} now={state.now} reload={reload} say={setNote} onTold={fromIsland ? () => { setView('island'); setFromIsland(false) } : undefined} /></main>}
      {view === 'import' && <main><Imports demo={!!state.demo} first={ship} act={act} tick={state.now} now={state.now} reload={reload} onMove={m => { setMoving(m); setView('move') }} /></main>}
      {view === 'move' && <main><Move demo={!!state.demo} first={ship} act={act} tick={state.now} cards={cards} me={state.me.name} from={moving} onUsed={() => setMoving(null)} /></main>}
      <main hidden={view !== 'board'}>
        <Ask list={list} tick={asked.current} offer={!!state.demo} />
        <section aria-labelledby="h-wait" className={waiting ? 'wait some' : 'wait'}>
          <h2 id="h-wait">Waiting for a person <span className="count">{waiting}</span></h2>
          {waiting === 0 && <p className="empty">Nothing is waiting. New proposals and disagreements show up here.</p>}
          {stuck.map(a => <p key={a.id} className="stuck">✋ <b>{a.name}</b> needs {a.mine ? 'you' : a.owner}: {a.task}</p>)}
          {paused.map(a => <p key={a.id} className="stuck">‖ <b>{a.name}</b> is paused and needs {a.mine ? 'you' : a.owner}. See AIs.</p>)}
          {!!state.reopened?.length && <p className="stuck">? The reason for {state.reopened.length === 1 ? 'a decision' : `${state.reopened.length} decisions`} changed. See the top of the page.</p>}
          {list([...disputed, ...proposed])}
        </section>
        {(view === 'board' || !state.demo) && <><SameSubjects act={act} tick={state.now} reload={reload} say={setNote} />
          <DoubtList act={act} tick={state.now} reload={reload} say={setNote} /></>}
        <section aria-labelledby="h-force">
          <div className="row"><h2 id="h-force">Decisions <span className="count">{force.length}</span></h2>
            <button onClick={() => setOpen({ kind: 'write' })}>Write a card</button></div>
          {contested > 0 && <p className="empty">{contested === 1 ? 'One more is' : `${contested} more are`} in force but disputed. See above.</p>}
          {force.length === 0 && contested === 0 && <p className="empty">The team has not agreed anything yet. Write a card, share it, then agree it.</p>}
          {list(force)}
        </section>
        {others.length > 0 && <section aria-labelledby="h-other">
          <h2 id="h-other">Facts, tasks, questions and limits <span className="count">{others.length}</span></h2>{list(others)}
        </section>}
        <section aria-labelledby="h-mine">
          <h2 id="h-mine">Only you can see these <span className="count">{mine.length}</span></h2>
          {mine.length === 0 && <p className="empty">Cards your AIs write start here, until you share them.</p>}
          {list(mine)}
        </section>
        {past.length > 0 && <details><summary>Replaced, dropped and deleted ({past.length})</summary>{list(past)}</details>}
        {state.cards_total > cards.length && <p className="empty">Showing {cards.length} of {state.cards_total} cards.</p>}
      </main>
      <aside hidden={view !== 'board'}>
        <section aria-labelledby="h-ai">
          <div className="row"><h2 id="h-ai">AIs</h2>
            {!state.demo && state.agents.length > 0 && <button className="second" onClick={() => setOpen({ kind: 'connect' })}>Connect an AI</button>}</div>
          {state.demo && <div className="invite"><button className="second" onClick={() => setOpen({ kind: 'own' })}>Connect your own AI</button><small> Claude Code or any MCP tool, to this copy only.</small></div>}
          {state.agents.length === 0 && !state.demo && <div className="invite"><p><b>No AI is connected yet.</b></p><p>Connect Claude Code, Codex or another tool. It then reads what the team decided before it works, and can propose cards here.</p>
            <button onClick={() => setOpen({ kind: 'connect' })}>Connect an AI</button></div>}
          <ul className="plain">{state.agents.map(a => (
            <li key={a.id} className={`agent ${a.state}`}>
              <Face kind="ai" look={animals.get(a.id)} />
              <div className="row"><b>{a.name}</b><span className="tag"><span aria-hidden>{STATE[a.state][0]} </span>{STATE[a.state][1]}</span></div>
              <small>{state.demo && <Kind state={state} id={a.id} />}{a.owner}’s AI{a.last_at ? `, ${a.activity ? DOING[a.activity] + ' ' : 'seen '}${when(a.last_at, state.now)}` : ''}{a.connected_at ? `. First connected ${when(a.connected_at, state.now)}` : ''}</small>
              {!a.mine && (a.task_state === 'blocked' || a.paused) && a.state !== 'stopped' && <button className="second" onClick={async () => { await act(`/api/agents/${a.id}/remind`).then(() => setNote(`${a.owner} sees your reminder in Atoll.`), e => setNote(e.message)); void reload() }}>Remind {a.owner}</button>}
              <Paused a={a} act={act} done={reload} say={setNote} />
              <Twice agent={a.id} state={state} act={act} done={reload} />
              {a.task && a.state !== 'stopped' && <p>{a.task_state === 'done' ? 'Finished: ' : a.task_state === 'blocked' ? 'Needs a person: ' : 'Working on: '}{a.task}</p>}
              {a.state !== 'stopped' && (a.mine || state.me.owner) && <details className="options"><summary aria-label={`Options for ${a.name}`}>Options</summary><div className="actions">
                {a.mine && <label className="check"><input type="checkbox" checked={!!a.may_share} onChange={async e => {
                  await post(`/api/agents/${a.id}/sharing`, { allowed: e.target.checked }).catch(error => setNote(error.message))
                  void reload()
                }} /> May share cards without asking me</label>}
                {a.mine && <Limits a={a} act={act} done={reload} />}
                {a.mine && <Looks kind="ai" now={a.look} taken={state.agents.map(x => x.look)} onChoose={async look => { await act(`/api/agents/${a.id}/look`, { look }); void reload() }} />}
                {(a.mine || state.me.owner) && <button className="link" onClick={() => setOpen({ kind: 'stop', agent: a })}
                  aria-label={`Disconnect ${a.name}`}>Disconnect</button>}
              </div></details>}
            </li>))}</ul>
        </section>
        <section aria-labelledby="h-people">
          <div className="row"><h2 id="h-people">People</h2>
            {state.me.owner && !state.demo && <button className="second" onClick={() => setOpen({ kind: 'invite' })}>Invite a person</button>}</div>
          <ul className="plain">{state.people.map(p => (
            <li key={p.id} className="agent"><Face kind="person" look={faces.get(p.id)} /><span>{p.name}{p.id === state.me.id && ' (you)'}{p.owner && ', team owner'}{p.left && ', left the team'}</span>
              <div className="actions">
                <button className="link" aria-label={`What only ${p.name} can explain`} onClick={() => setOpen({ kind: 'knows', id: p.id, name: p.name })}>{p.id === state.me.id ? 'What only you know' : 'What only they know'}</button>
                {p.id === state.me.id && <Looks kind="person" now={p.look} taken={state.people.map(x => x.look)} onChoose={async look => { await act('/api/me/look', { look }); void reload() }} />}
                {state.me.owner && !p.owner && !p.left && <>
                {!state.demo && <button className="link" aria-label={`${p.name} lost their key`} onClick={() => setOpen({ kind: 'again', id: p.id, name: p.name })}>Lost their key</button>}
                <button className="link" aria-label={`Remove ${p.name}`} onClick={() => setOpen({ kind: 'remove', id: p.id, name: p.name })}>Remove</button></>}
              </div>
            </li>))}</ul>
        </section>
        <section aria-labelledby="h-events" className="log">
          <h2 id="h-events">What happened</h2>
          <ol className="plain events">{state.events.slice(0, 30).map(e => (
            <li key={e.id}>{sentence(e)}{e.private && <span className="tag">🔒 Only you</span>} <small>{when(e.at, state.now)}</small></li>))}</ol>
          <button className="link" onClick={checkLog} disabled={log === 'checking'}>Check the log for changes</button>
          <p role="status">{log === 'checking' ? 'Checking…' : log === 'intact' ? '✓ The log is intact.'
            : log === 'broken' ? '✕ The log does not add up. Something was changed outside Atoll.'
              : log === 'failed' ? '✕ The log could not be checked. Try again.' : ''}</p>
        </section>
        <details className="settings"><summary>Settings</summary>
        <Helper state={state} act={act} reload={reload} say={setNote} />
        {state.me.owner && <button className="link stop" onClick={() => setOpen({ kind: 'team' })}>Delete this team</button>}
        {state.me.owner && <small>Team ID: {state.team.id}. Only the server's settings need it.</small>}
        </details>
      </aside>
      </div>

      {open?.kind === 'act' && <ActDialog action={open.action} card={open.card} act={act} onClose={() => { setOpen(null); void reload() }} onDone={done} />}
      {open?.kind === 'write' && <WriteDialog replaces={open.replaces} edit={open.edit} explains={open.explains} act={act} onClose={() => setOpen(null)} onDone={done} />}
      {open?.kind === 'connect' && <ConnectDialog agents={state.agents} again={open.again} act={act} reload={reload} onClose={() => done()} />}
      {open?.kind === 'invite' && <InviteDialog act={act} onClose={() => done()} />}
      {open?.kind === 'again' && <InviteDialog person={open} act={act} onClose={() => done()} />}
      {open?.kind === 'remove' && <SureDialog title={`Remove ${open.name}`} button={`Remove ${open.name}`} onClose={() => setOpen(null)}
        onSure={async () => { await act(`/api/people/${open.id}/remove`); done(`${open.name} was removed.`) }}>
        <p>They are signed out and their AIs stop at once. Their shared cards stay, and you settle objections to their decisions. Their imports are deleted.</p>
        <OnlyTheyKnow id={open.id} me={false} tick={state.now} /></SureDialog>}
      {open?.kind === 'knows' && <Dialog title={open.id === state.me.id ? 'What only you know' : `What only ${open.name} knows`} onClose={() => setOpen(null)}>
        <OnlyTheyKnow id={open.id} me={open.id === state.me.id} tick={state.now} onExplain={c => setOpen({ kind: 'write', explains: c })} /></Dialog>}
      {open?.kind === 'stop' && <SureDialog title={`Disconnect ${open.agent.name}`} button={`Disconnect ${open.agent.name}`} onClose={() => setOpen(null)}
        onSure={async () => { await act(`/api/agents/${open.agent.id}/stop`); done(`${open.agent.name} was disconnected.`) }}>
        <p>Its key stops working at once. To use it again, connect it as a new AI.</p></SureDialog>}
      {open?.kind === 'team' && <SureDialog title="Delete this team" button="Delete the team for ever" type={state.team.name} onClose={() => setOpen(null)}
        onSure={async name => { await act('/api/team/delete', { name }); done() }}>
        <p>This removes every card, person, AI and the whole log. It cannot be undone.</p></SureDialog>}
      {open?.kind === 'own' && <OwnAi state={state} act={act} reload={reload} onClose={() => setOpen(null)} />}
      {askPin && <PinDialog onAnswer={ok => pinAnswer.current(ok)} />}
    </div>
  )
}
