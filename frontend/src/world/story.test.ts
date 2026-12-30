import assert from 'node:assert/strict'
import { test } from 'node:test'
import { madeUp, STEPS } from '../../preview/made-up.ts'
import { SLOTS } from './map.ts'
import { story } from './story.ts'

const T = 1_800_000_000_000
const at = (seconds: number | null, now = T) => { const { state, ripples } = madeUp(T, seconds === null ? now : T + seconds * 1000, seconds === null ? null : T); return { state, ripples, ...story(state, ripples, state.now) } }
const who = (s: ReturnType<typeof at>, id: string) => s.beings.find(b => b.id === id)

test('everybody is where their real status puts them', () => {
  const s = at(null)
  assert.deepEqual(['a1', 'a2', 'a3', 'a4', 'a5'].map(i => who(s, i)!.pose), ['work', 'work', 'read', 'needs', 'free'])
  assert.equal(who(s, 'p1'), undefined, 'a person is there only after they did something')
})

test('every pose except free names a real event or status, and free never looks busy', () => {
  for (const x of [null, 0, 6, 11, 20, 26, 33]) {
    const s = at(x), ids = new Set(s.state.events.map(e => e.id))
    for (const b of s.beings) {
      if (b.pose === 'free') assert.ok(b.because === '' && b.word.startsWith('Free') && b.place === 'free')
      else assert.ok(ids.has(b.because) || b.because.startsWith('status:'), `${b.name} ${b.pose}: ${b.because}`)
    }
  }
})

test('nobody is told before the event, and green comes only from a confirmation', () => {
  assert.ok(at(STEPS.tell - 1).beings.every(b => b.change?.status !== 'told') && at(STEPS.tell - 1).waves.length === 0)
  const told = at(STEPS.tell + 1)
  assert.deepEqual(told.waves[0].to.sort(), ['a1', 'a2', 'a3'])
  assert.ok(['a1', 'a2', 'a3'].every(i => who(told, i)!.pose === 'told'))
  assert.ok(!who(told, 'a4')!.change && !who(told, 'a5')!.change, 'the others carry on')
  const seen = at(STEPS.seen[2] + 1)
  assert.ok(seen.beings.every(b => b.change?.status !== 'confirmed'))
  const first = at(STEPS.confirm[0] + 1)
  assert.deepEqual(['a2', 'a1', 'a3'].map(i => who(first, i)!.change!.status), ['confirmed', 'seen', 'seen'])
})

test('a new decision stands where the old one stood', () => {
  const stone = (s: ReturnType<typeof at>) => s.stones.find(x => x.card.subject === 'Database')!
  assert.equal(stone(at(null)).at, stone(at(1)).at)
  assert.equal(stone(at(1)).card.value, 'Postgres')
})

test('no two share a place, and each AI has its own animal', () => {
  const { state } = madeUp(T, T, null)
  state.agents = Array.from({ length: 24 }, (_, i) => ({ ...state.agents[i % 5], id: 'x' + i, name: 'AI ' + i, state: i % 3 ? 'active' : 'asleep' }))
  const s = story(state, [], T)
  const used = s.beings.map(b => b.slot)
  assert.ok(used.every(id => SLOTS.some(x => x.id === id)))
  console.log('places used', new Set(used).size, 'of', used.length)
  assert.equal(new Set(story(madeUp(T, T, null).state, [], T).beings.map(b => b.model)).size, 5)
  assert.equal(new Set(used).size, used.length)
})

test('more AIs than places: nobody shares one, and the rest are counted', () => {
  const { state } = madeUp(T, T, null)
  state.agents = Array.from({ length: 120 }, (_, i) => ({ ...state.agents[i % 5], id: 'x' + i, name: 'AI ' + i, task: null }))
  const s = story(state, [], T)
  assert.equal(s.beings.length + s.more, 120)
  assert.ok(s.beings.length >= 30 && new Set(s.beings.map(b => b.slot)).size === s.beings.length)
})

test('the same input gives the same answer', () => assert.deepEqual(at(12).beings, at(12).beings))
