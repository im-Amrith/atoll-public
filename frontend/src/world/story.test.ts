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
  assert.deepEqual(told.waves[0].to.map(x => x.id).sort(), ['a1', 'a2', 'a3'])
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

test('an AI with a task is never called free, however many owners there are', () => {
  const { state } = madeUp(T, T, null)
  state.agents = Array.from({ length: 14 }, (_, i) => ({ ...state.agents[0], id: 'x' + i, name: 'AI ' + i, owner: 'Owner ' + i % 5 }))
  const s = story(state, [], T)
  assert.ok(s.beings.every(b => b.pose === 'work'))
  assert.equal(s.beings.filter(b => b.slot.startsWith('workshop')).length, 9)
})

test('an AI types only while there are fresh signs of work', () => {
  const { state } = madeUp(T, T, null), one = state.agents[0]
  const busy = (more: object) => { state.agents = [{ ...one, ...more }]; return story(state, [], T).beings[0].busy }
  assert.equal(busy({ activity: 'using_tool', activity_at: T - 10_000 }), true)
  assert.equal(busy({ activity: 'using_tool', activity_at: T - 200_000 }), false)
  assert.equal(busy({ activity: 'waiting', activity_at: T - 1000 }), false)
})

test('the same input gives the same answer', () => assert.deepEqual(at(12).beings, at(12).beings))

test('the 8 signs that matter most, a private card on none of them, and a sign keeps its place when its state changes', () => {
  const { state, ripples } = madeUp(T, T, null), base = state.cards[1]
  const card = (i: number, more: object) => ({ ...base, id: 'c' + i, subject: 'S' + i, subject_key: 's' + i, agreed_at: T - i * 1000, shared_at: T - i * 1000, ...more })
  state.cards = [...Array.from({ length: 12 }, (_, i) => card(i, {})), card(20, { status: 'disputed', agreed_at: 1, shared_at: 1 }), card(21, { status: 'proposed', in_force: false, shared_at: 2 }), card(22, { shared: false })]
  const s = story(state, ripples, T).stones
  assert.equal(s.length, 8)
  assert.deepEqual(s.map(x => x.id).sort(), ['c0', 'c1', 'c2', 'c20', 'c21', 'c3', 'c4', 'c5'].sort())
  const before = s.find(x => x.id === 'c3')!.at
  state.cards = state.cards.map(c => c.id === 'c3' ? { ...c, status: 'disputed' } : c)
  assert.equal(story(state, ripples, T).stones.find(x => x.id === 'c3')!.at, before)
})

test('an AI that is told later gets its light later', () => {
  const { state, ripples } = madeUp(T, T + 20_000, T)
  ripples[0].items[1] = { ...ripples[0].items[1], status: 'not_told', told_at: null }
  assert.equal(story(state, ripples, state.now).waves[0].to.length, 2)
  ripples[0].items[1] = { ...ripples[0].items[1], status: 'told', told_at: T + 19_000 }
  const to = story(state, ripples, state.now).waves[0].to
  assert.equal(to.find(x => x.id === ripples[0].items[1].agent_id)!.since, T + 19_000)
})

const clash = (more = {}) => {
  const { state } = madeUp(T, T, null), [a, b] = [state.cards[0], { ...state.cards[2], id: 'x2', subject: 'Database', value: 'Firebase', agent: 'Ravi’s Codex', agent_id: 'a2', shared_at: T, ...more }]
  a.agent = 'Asha’s Claude'; a.agent_id = 'a1'
  state.cards.push(b); state.clashes = [{ card_id: a.id, other_id: b.id }]
  return state
}
test('two AIs whose shared decisions disagree sit at the round table, and both choices are there', () => {
  const s = story(clash(), [], T)
  assert.deepEqual(s.table!.cards.map(c => c.value), ['MongoDB', 'Firebase'])
  assert.deepEqual(s.beings.filter(b => b.place === 'table').map(b => [b.name, b.slot]).sort(), [['Asha’s Claude', 'table-0'], ['Ravi’s Codex', 'table-1']])
})
test('a private card never lies on the table, not even for its owner', () => {
  const s = story(clash({ shared: false, shared_at: null }), [], T)
  assert.equal(s.table, null); assert.ok(s.beings.every(b => b.place !== 'table'))
})
test('nobody sits there without an AI, and a settled one is gone', () => {
  assert.deepEqual(story(clash({ agent: null, agent_id: null }), [], T).beings.filter(b => b.place === 'table').map(b => b.name), ['Asha’s Claude'])
  assert.equal(story(clash({ status: 'dropped' }), [], T).table, null)
})
test('a chosen character is used, and nobody else gets the same', () => {
  const { state } = madeUp(T, T, null), free = story(state, [], T).beings
  state.agents[0].look = free[1].model.replace('cube-pets/animal-', '')
  const now = story(state, [], T).beings
  assert.equal(now.find(b => b.id === state.agents[0].id)!.model, free[1].model); assert.equal(new Set(now.map(b => b.model)).size, now.length)
})
test('a person walks in, stays a while, walks back and is gone', () => {
  const { state } = madeUp(T, T, null), e = state.events.find(e => e.kind === 'card_agreed')!
  const at = (s: number) => { e.at = T - s * 1000; const p = story(state, [], T).beings.find(b => b.kind === 'person'); return p && p.pose }
  assert.deepEqual([at(5), at(50), at(75)], ['settle', 'leave', undefined])
})

const wrote = (kind: string, more: object) => {
  const { state } = madeUp(T, T, null)
  state.events.unshift({ id: 'm1', kind, at: T - 5000, by: state.agents[0].name, by_ai: true, card_id: null, subject: null, other: null, person: null, agent: state.agents[1].name, detail: 'ask', private: false, by_id: state.agents[0].id, agent_id: state.agents[1].id, ...more })
  return state
}
test('an AI that really wrote goes to the post office, and back after a minute', () => {
  const state = wrote('message_sent', {}), at = (n: number) => story(state, [], n).beings.find(b => b.id === state.agents[0].id)!
  assert.deepEqual([at(T).pose, at(T).slot, at(T).because], ['talk', 'post-1', 'm1']); assert.ok(at(T).word.startsWith('Asked')); assert.notEqual(at(T + 60_000).pose, 'talk')
})
test('a stand-in stands there beside its sleeping AI, and is named as one', () => {
  const state = wrote('standin_answered', { by: 'The server', by_id: 'atoll', by_ai: false, detail: 'found' }); state.agents[1].state = 'asleep'
  const s = story(state, [], T).beings, it = s.find(b => b.standsFor)!
  assert.equal(it.standsFor, state.agents[1].id); assert.ok(it.name.endsWith('stand-in')); assert.equal(s.find(b => b.id === state.agents[1].id)!.pose, 'sleep')
  assert.ok(story(state, [], T + 60_000).beings.every(b => !b.standsFor))
})
test('an AI that read and then answered is at the post office, and one that read later is in the library', () => {
  const state = wrote('message_sent', {}), a = state.agents[0], pose = () => story(state, [], T).beings.find(b => b.id === a.id)!.pose
  a.activity = 'reading'; a.activity_at = T - 9000; assert.equal(pose(), 'talk')
  a.activity_at = T - 1000; assert.equal(pose(), 'read')
})
test('a paused AI raises its hand at its desk, and says whom it needs', () => {
  const { state } = madeUp(T, T, null), a = state.agents[1]
  a.paused = true; a.paused_at = T - 1000
  const b = story(state, [], T).beings.find(b => b.id === a.id)!
  assert.deepEqual([b.pose, b.word, b.place], ['needs', 'Paused. It needs Ravi', 'workshop'])
})
