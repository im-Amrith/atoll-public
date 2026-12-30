// A fresh tester's attack on step 4. A failing test here is a finding.
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { beats, moment, onward } from './replay.ts'
import { story } from './story.ts'

const T = 1_800_000_000_000
const ai = (id: string, name: string, owner: string, more = {}) => ({ id, name, tool: 'x', owner, mine: false, look: null, state: 'active', activity: null, activity_at: null, last_at: T, connected_at: T - 9e5, task: null, task_state: null, task_at: null, relies_on: [], may_share: null, reconnect: false, ...more })
const card = (id: string, value: string, more = {}) => ({ id, type: 'decision', subject: 'Database', subject_key: 'database', value, text: value, owner: 'Asha', status: 'proposed', in_force: false, shared: true, shared_at: T - 5000, agreed_at: null, agent: null, objections: [], ...more })
const event = (id: string, kind: string, at: number, more = {}) => ({ id, kind, at, by: 'Asha', by_id: 'p1', agent_id: null, by_ai: false, card_id: null, subject: null, other: null, person: null, agent: null, detail: null, private: false, ...more })
const state = (more = {}) => ({ now: T, me: { id: 'p1', name: 'Asha' }, people: [{ id: 'p1', name: 'Asha', look: null }, { id: 'p2', name: 'Ravi', look: null }], agents: [], cards: [], clashes: [], events: [], ...more }) as any

test('two AIs with the same name: each says its own choice at the table', () => {
  const s = story(state({ agents: [ai('a', 'Claude', 'Asha'), ai('b', 'Claude', 'Ravi', { connected_at: T - 8e5 })], cards: [card('x', 'Postgres', { agent: 'Claude', agent_id: 'a', owner: 'Asha' }), card('y', 'MongoDB', { agent: 'Claude', agent_id: 'b', owner: 'Ravi', shared_at: T - 4000 })], clashes: [{ card_id: 'x', other_id: 'y' }] }), [], T)
  const b = s.beings.find(b => b.id === 'b')!, a = s.beings.find(b => b.id === 'a')!
  assert.notEqual(a.slot, b.slot, `both sit on ${a.slot}`); assert.ok(b.word.startsWith('Says Database: MongoDB'), 'Ravi’s Claude: ' + b.word)
})
test('two teammates with the same name: only the one who agreed walks in', () => {
  const s = story(state({ people: [{ id: 'p1', name: 'Asha', look: null }, { id: 'p2', name: 'Asha', look: null }], cards: [card('x', 'Postgres', { status: 'agreed', in_force: true })], events: [event('e', 'card_agreed', T - 1000, { card_id: 'x' })] }), [], T)
  assert.equal(s.beings.filter(b => b.kind === 'person').length, 1)
})
test('a person who agrees a decision that replaces another walks in, too', () => {
  const s = story(state({ cards: [card('x', 'Postgres', { status: 'replaced' }), card('y', 'MongoDB', { status: 'agreed', in_force: true })],
    events: [event('3', 'ripple_opened', T - 1000, { card_id: 'y' }), event('2', 'card_replaced', T - 1000, { card_id: 'x' }), event('1', 'card_agreed', T - 1000, { card_id: 'y' })] }), [], T)
  assert.equal(s.beings.filter(b => b.kind === 'person').length, 1)
})
test('30 AIs of 6 owners, 12 decisions: no shared place, nobody lost without a count', () => {
  const s = story(state({ agents: Array.from({ length: 30 }, (_, i) => ai('a' + i, 'AI ' + i, 'O' + i % 6, i % 3 ? { task: 'T', task_state: 'working', task_at: T } : {})), cards: Array.from({ length: 12 }, (_, i) => card('c' + i, 'v' + i, { subject_key: 's' + i })) }), [], T)
  assert.equal(new Set(s.beings.map(b => b.slot)).size, s.beings.length); assert.equal(s.beings.length + s.more, 30); assert.equal(s.stones.length, 8)
})
test('playing stops at every event, activity of an AI too', () => {
  const past = { from: T, to: T + 9e6, events: [event('e', 'agent_connected', T + 1000)], cards: {}, people: {}, links: {}, clashes: {}, ripples: {}, parts: {}, imports: {}, moves: {},
    agents: { a: [[T, ai('a', 'Claude', 'Asha', { last_at: null })], [T + 4e6, { last_at: T + 4e6, activity: 'reading', activity_at: T + 4e6 }]] } } as any
  let at = T, seen = false
  for (let i = 0; i < 4000 && at < past.to; i++) { at = onward(beats(past), at, 800, past.to); if (moment(past, state(), at).state.agents[0].activity === 'reading' && at < T + 4e6 + 9e4) seen = true }
  assert.ok(seen, 'the AI read the decisions, and playing jumped over it')
})
