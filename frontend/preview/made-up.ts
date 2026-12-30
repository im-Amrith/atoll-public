// Made-up data for the checkpoint. It has the same shape as the real answers of the server, and goes through the same story function.
import type { Harbour } from '../src/world/ships.ts'
import type { Agent, Card, Happened, Part, Ripple, State } from '../src/api'

const card = (id: string, subject: string, value: string, status: string, owner: string, reason: string, at: number, more: Partial<Card> = {}): Card => ({
  id, version: '1', type: 'decision', subject, value, text: `${subject}: ${value}.`, proof: '', owner, status, in_force: status !== 'proposed', shared: true, subject_key: subject.toLowerCase(), reason,
  source: '', mine: owner === 'Asha', agent: null, agent_id: null, agreed_by: status === 'proposed' ? null : 'Asha', agreed_at: at, created_at: null, shared_at: at, can_settle: owner === 'Asha', settler: owner,
  objections: [], clashes: [], would_replace: [], relies_on: [], may_rely_on: [], relied_on_by: [], ...more })
const agent = (id: string, name: string, owner: string, task: string | null, task_state: string | null, at: number): Agent => ({
  id, name, tool: 'claude-code', owner, mine: owner === 'Asha', state: 'active', activity: 'using_tool', last_at: at, connected_at: at - 3 * 3600_000, look: null, task, task_state, activity_at: at, task_at: at, relies_on: [], may_share: null, reconnect: false })

const IDS: Record<string, string> = { Asha: 'p1', Ravi: 'p2', 'Asha’s Claude': 'a1', 'Ravi’s Codex': 'a2', 'Asha’s tester': 'a3', 'Ravi’s writer': 'a4', 'Asha’s helper': 'a5' }

/** Seconds after the change was agreed at which each made-up thing happens. */
export const STEPS = { agree: 0, tell: 5, seen: [10, 12, 14], confirm: [19, 25, 31], done: 32 }

export function madeUp(start: number, now: number, changed: number | null): { state: State; ripples: Ripple[] } {
  const ago = (minutes: number) => start - minutes * 60_000
  let n = 0
  const events: Happened[] = []
  const add = (at: number, kind: string, by: string, more: Partial<Happened> = {}) => at <= now && events.push({ id: `made-up-${n++}`, kind, at, by, by_ai: false, card_id: null, subject: null, other: null, person: null, agent: null, detail: null, private: false, by_id: IDS[by] ?? '', agent_id: IDS[more.agent ?? ''] ?? null, ...more })
  const ai = (at: number, name: string, kind: string, detail: string) => add(at, kind, name, { by_ai: true, agent: name, detail })
  add(ago(210), 'card_agreed', 'Asha', { card_id: 'db', subject: 'Database' })
  add(ago(180), 'card_agreed', 'Ravi', { card_id: 'sign', subject: 'Sign-in' })
  add(ago(95), 'card_shared', 'Ravi', { card_id: 'day', subject: 'Release day' })
  add(ago(50), 'card_objected', 'Ravi', { card_id: 'app', subject: 'Phone app' })
  ai(ago(130), 'Asha’s Claude', 'task_changed', 'working'); ai(ago(131), 'Asha’s Claude', 'activity', 'reading'); ai(ago(22), 'Asha’s Claude', 'activity', 'using_tool')
  ai(ago(64), 'Ravi’s Codex', 'task_changed', 'working'); ai(ago(65), 'Ravi’s Codex', 'activity', 'reading'); ai(ago(6), 'Ravi’s Codex', 'activity', 'using_tool')
  ai(ago(40), 'Asha’s tester', 'task_changed', 'working'); ai(start - 1000, 'Asha’s tester', 'activity', 'reading')
  ai(ago(12), 'Ravi’s writer', 'task_changed', 'blocked'); ai(ago(30), 'Ravi’s writer', 'activity', 'using_tool')
  ai(ago(25), 'Asha’s helper', 'task_changed', 'done')
  const s = (x: number) => (changed ?? Infinity) + x * 1000, is = (x: number) => now >= s(x)
  const db = card('db', 'Database', 'MongoDB', 'agreed', 'Asha', 'Quick to start with', ago(210), { relied_on_by: [] })
  const next = card('db2', 'Database', 'Postgres', 'agreed', 'Asha', 'Orders need transactions', s(0), { subject_key: 'database' })
  const cards = [is(0) ? next : db,
    card('sign', 'Sign-in', 'Email link', 'agreed', 'Ravi', 'Nobody forgets a password', ago(180)),
    card('host', 'Hosting', 'Render', 'agreed', 'Asha', 'Free, and close enough', ago(170)),
    card('day', 'Release day', 'Wednesday', 'proposed', 'Ravi', 'Support works on Thursday', ago(95), { agent: 'Ravi’s Codex', agent_id: 'a2' }),
    card('app', 'Phone app', 'Flutter', 'disputed', 'Asha', 'One code for both phones', ago(140), { objections: [{ by: 'Ravi', reason: 'We only know React', at: ago(50) }] })]
  const agents = [
    agent('a1', 'Asha’s Claude', 'Asha', 'Building the login page', 'working', ago(22)), agent('a2', 'Ravi’s Codex', 'Ravi', 'Writing the orders API', 'working', ago(6)),
    agent('a3', 'Asha’s tester', 'Asha', 'Testing the payment form', 'working', start), agent('a4', 'Ravi’s writer', 'Ravi', 'Which price goes on the page?', 'blocked', ago(12)),
    agent('a5', 'Asha’s helper', 'Asha', null, null, ago(25))]
  const uses: Record<string, string[]> = { a1: ['sign', is(0) ? 'db2' : 'db'], a2: [is(0) ? 'db2' : 'db', 'host'], a3: ['sign', is(0) ? 'db2' : 'db'] }
  for (const a of agents) a.relies_on = cards.filter(c => uses[a.id]?.includes(c.id)).map(c => ({ id: c.id, subject: c.subject, value: c.value, status: c.status, in_force: c.in_force }))
  agents[0].task_at = ago(130); agents[1].task_at = ago(64); agents[2].task_at = ago(40); agents[2].activity = 'reading'; agents[2].activity_at = start - 1000
  for (const a of agents.slice(0, 2)) a.activity_at = now - 20_000
  const names = ['Ravi’s Codex', 'Asha’s Claude', 'Asha’s tester'], ids = ['a2', 'a1', 'a3']
  const why = ['Its orders API stores data in the old database', 'Its login page reads users through the orders API', 'It tests the login page and the orders API']
  if (changed) {
    add(s(0), 'card_agreed', 'Asha', { card_id: 'db2', subject: 'Database' })
    add(s(0) + 1, 'ripple_opened', 'Asha', { card_id: 'db2', subject: 'Database' })
    add(s(STEPS.tell), 'ripple_told', 'Asha', { card_id: 'db2', subject: 'Database' })
    names.forEach((name, i) => {
      add(s(STEPS.tell) + 1, 'change_told', 'Asha', { agent: name })
      ai(s(STEPS.seen[i]), name, 'change_seen', ''); ai(s(STEPS.confirm[i]), name, 'change_confirmed', '')
    })
    add(s(STEPS.done), 'ripple_done', 'Atoll', { card_id: 'db2', subject: 'Database' })
  }
  const items = names.map((name, i): Part => ({
    id: 'p' + i, part: null, name: agents.find(a => a.id === ids[i])!.task!, type: 'task', group: 'must', why: why[i], because: '', place: i + 1, step: i + 1, after: i ? [agents.find(a => a.id === ids[i - 1])!.task!] : [],
    circle: false, agent: name, agent_id: ids[i], person: name.startsWith('Asha') ? 'Asha' : 'Ravi', only_you: false, mine: name.startsWith('Asha'), note: '', can_confirm: false, told_at: is(STEPS.tell) ? s(STEPS.tell) + 1 : null,
    status: is(STEPS.confirm[i]) ? 'confirmed' : is(STEPS.seen[i]) ? 'seen' : is(STEPS.tell) ? 'told' : 'planned' }))
  const ripples: Ripple[] = is(0) ? [{ id: 'r1', kind: 'replaced', state: is(STEPS.done) ? 'done' : is(STEPS.tell) ? 'running' : 'planned', paused: false, by: 'Asha', opened_at: s(0), done_at: is(STEPS.done) ? s(STEPS.done) : null,
    card: { id: 'db2', subject: 'Database', value: 'Postgres', text: '', in_force: true }, before: [{ id: 'db', subject: 'Database', value: 'MongoDB', text: '', in_force: false }], items, untouched: 4, seen: '', may_run: true }] : []
  return { state: { now, team: { id: 't', name: 'Made-up team' }, me: { id: 'p1', name: 'Asha', owner: true, has_pin: true, pin_fresh: true },
    people: [{ id: 'p1', name: 'Asha', owner: true, left: false, look: null }, { id: 'p2', name: 'Ravi', owner: false, left: false, look: null }], agents, cards, cards_total: cards.length, clashes: [], events: events.sort((a, b) => b.at - a.at), helper: null }, ripples }
}

/** ?ships shows an import, a chat being moved and two being merged. With ?ships=sail they are just coming in. */
export const madeUpHarbour = (at: number): Harbour => ({
  imports: [{ id: 'i1', kind: 'slack', name: 'Team Slack, November', state: 'review', parts: 4, read: 4, waiting: 9, kept: 2, started_at: at, left_at: null, groups: { likely: 4, open: 2, maybe: 3 } }],
  moves: [{ id: 'm1', goal: 'Finish the shop page', state: 'running', round: 2, agent: 'Asha’s helper', agent_id: 'a5', made_at: at, questions: 6, score: 4, passed: false, merge: false, done_at: null, left_at: null },
    { id: 'm2', goal: 'Plan the launch', state: 'open', round: 1, agent: null, agent_id: null, made_at: at + 1, questions: 5, score: 0, passed: false, merge: true, done_at: null, left_at: null }] })

/** ?table: two shared decisions disagree, and two AIs have gone to sleep. */
export function madeUpTable(state: State) {
  const a = state.cards.find(c => c.id === 'host')!
  a.agent = 'Asha’s Claude'; a.agent_id = 'a1'
  state.cards.push({ ...a, id: 'host2', value: 'Railway', agent: 'Ravi’s Codex', agent_id: 'a2', owner: 'Ravi', mine: false, in_force: false, status: 'proposed', shared_at: a.shared_at! + 1000 })
  state.clashes = [{ card_id: 'host', other_id: 'host2' }]
  for (const id of ['a4', 'a5']) Object.assign(state.agents.find(x => x.id === id)!, { state: 'asleep' })
}
