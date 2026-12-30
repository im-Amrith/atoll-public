import { strict as assert } from 'node:assert'
import { test } from 'node:test'
import type { State } from '../api'
import { beats, moment, onward, type Past } from './replay.ts'
import { story } from './story.ts'

const T = 1_798_600_000_000, S = 1000, M = 60 * S
const card = { id: 'c1', type: 'decision', subject: 'Database', subject_key: 'database', value: 'Postgres', text: 'We use Postgres', owner: 'Asha', agent: 'Claude', objections: [], status: 'proposed', in_force: false, shared: false, shared_at: null, agreed_at: null, created_at: null }
const event = (at: number, kind: string, more = {}) => ({ id: kind + at, kind, at, by: 'Asha', by_id: 'p1', agent_id: null, by_ai: false, card_id: 'c1', subject: 'Database', other: null, person: null, agent: null, detail: null, private: false, ...more })
const past = {
  from: T, to: T + 60 * M,
  cards: { c1: [[T + 10 * M, { ...card, shared: true, shared_at: T + 10 * M }], [T + 20 * M, { status: 'agreed', in_force: true, agreed_at: T + 20 * M }]] },
  agents: { a1: [[T, { id: 'a1', name: 'Claude', owner: 'Asha', mine: true, stopped: false, last_at: T, activity: null, activity_at: null, connected_at: T, task: null, task_state: null, task_at: null, work: null, look: 'panda' }],
    [T + 12 * M, { last_at: T + 12 * M, task: 'Build', task_state: 'working', task_at: T + 12 * M, work: 'w1' }]] },
  people: { p1: [[T, { id: 'p1', name: 'Asha', owner: true, left: false, look: null }]] }, links: { l1: [[T + 12 * M, { from: 'w1', to: 'c1' }]] }, clashes: {}, ripples: {}, parts: {},
  imports: { i1: [[T + 30 * M, { id: 'i1', kind: 'slack', name: 'Export', state: 'reading', parts: 2, read: 0, waiting: 0, kept: 0, started_at: T + 30 * M, left_at: null, groups: {}, past: true }], [T + 40 * M, { state: 'done', left_at: T + 40 * M }]] }, moves: {},
  events: [event(T + 20 * M, 'card_agreed'), event(T + 10 * M, 'card_shared')],
} as unknown as Past
const live = { me: { id: 'p1' }, events: [], cards: [{ ...card, value: 'The present' }], agents: [], people: [], clashes: [] } as unknown as State
const scene = (at: number) => { const m = moment(past, live, at); return story(m.state, m.ripples, at, m.harbour) }

test('a card is there from the moment it was shared, and nothing before says so', () => {
  assert.ok(!JSON.stringify(moment(past, live, T + 10 * M - 1)).includes('Postgres'))
  assert.deepEqual([9, 11, 21].map(m => scene(T + m * M).stones.map(s => s.look)), [[], ['waiting'], ['agreed']])
})
test('nothing of the present shows in the past', () => assert.ok(!JSON.stringify(moment(past, live, T + 30 * M)).includes('The present')))
test('the slider is the clock: who sleeps, works, walks in and sails follows from it', () => {
  assert.deepEqual([1, 11.9, 13, 28].map(m => scene(T + m * M).beings[0].pose), ['free', 'free', 'work', 'sleep'])
  const people = (at: number) => scene(at).beings.filter(b => b.kind === 'person').map(b => b.pose)
  assert.deepEqual([people(T + 19 * M), people(T + 20 * M + 5 * S), people(T + 20 * M + 50 * S), people(T + 22 * M)], [[], ['settle'], ['leave'], []])
  assert.deepEqual([29, 31, 41].map(m => scene(T + m * M).ships.length), [0, 1, 0])
  assert.deepEqual(moment(past, live, T + 13 * M).state.agents[0].relies_on.map(c => c.id), ['c1'])
})
test('the same time always gives the same picture, in any order', () => {
  const a = JSON.stringify(scene(T + 21 * M)); scene(T + 2 * M); assert.equal(JSON.stringify(scene(T + 21 * M)), a)
})
test('playing skips quiet time, never an event, and stops at the end', () => {
  const b = beats(past), seen = new Set<number>(); let at = past.from, steps = 0
  while (at < past.to && steps++ < 5000) { const next = onward(b, at, 1000, past.to); for (const x of b) if (x > at && x <= next) { seen.add(x); assert.ok(x - at <= 4000) } assert.ok(next > at); at = next }
  assert.equal(seen.size, b.length); assert.equal(at, past.to); assert.ok(steps < 200)
})
