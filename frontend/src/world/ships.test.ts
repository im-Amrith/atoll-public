import assert from 'node:assert/strict'
import { test } from 'node:test'
import { madeUp } from '../../preview/made-up.ts'
import { ANCHORS, BOATS, BUILDINGS, DOCK, EMPTY, height, HOME, HUT, STONES } from './map.ts'
import { course, CRATES, NOTHING, on, SAIL, ships, type Harbour } from './ships.ts'
import { story } from './story.ts'

const T = 1_800_000_000_000
const job = (more = {}) => ({ id: 'i1', kind: 'slack', name: 'Team chat', state: 'review', parts: 3, read: 3, waiting: 5, kept: 0, started_at: T, left_at: null, groups: { likely: 3, maybe: 2 }, ...more })
const move = (more = {}) => ({ id: 'm1', goal: 'Open the shop', state: 'running', round: 1, agent: 'Asha’s Claude', agent_id: 'a1', made_at: T, questions: 4, score: 0, passed: false, merge: false, done_at: null, left_at: null, ...more })
const at = (h: Partial<Harbour>, now = T + 60_000) => story(madeUp(now, now, null).state, [], now, {}, { ...NOTHING, ...h })

test('without an import or a move nothing is there, and nobody else looks different', () => {
  const s = at({})
  assert.deepEqual(s.ships, [])
  assert.deepEqual(at({ imports: [job()] }).beings, s.beings)
})

test('a crate for each group of proposals, and none once the review is over', () => {
  assert.deepEqual(at({ imports: [job()] }).ships[0].crates.map(c => c.many), [3, 2])
  const gone = at({ imports: [job({ state: 'done', waiting: 0, kept: 2, left_at: T + 55_000 })] }).ships[0]
  assert.deepEqual(gone.crates, []); assert.equal(gone.left, T + 55_000)
  assert.deepEqual(at({ imports: [job({ state: 'done', left_at: T + 1000 })] }).ships, [])
})

test('the new AI stays on the boat until it passes', () => {
  const pose = (more = {}, now?: number) => { const b = at({ moves: [move(more)] }, now).beings.find(b => b.id === 'a1')!; return [b.place, b.word] }
  assert.equal(pose()[0], 'boat')
  assert.deepEqual(pose({ state: 'done', score: 1 }), ['boat', '! Did not pass the quiz: 1 of 4'])
  assert.notEqual(pose({ state: 'done', score: 4, passed: true })[0], 'boat')
  assert.notEqual(pose({ state: 'open', agent_id: null })[0], 'boat')
  assert.notEqual(pose({}, T + 5000)[0], 'boat') // the boat is still at sea
})

test('a ship moves only after it came or left, and then stops', () => {
  const s = { kind: 'import' as const, berth: 0, since: T, left: null }
  assert.notDeepEqual(course(s, T + 1000), course(s, T + 2000))
  assert.deepEqual(course(s, T + SAIL), course(s, T + 9e8))
  assert.ok(Math.hypot(course(s, T + SAIL).x - ANCHORS[0].x, course(s, T + SAIL).z - ANCHORS[0].z) < 1e-6)
})

test('ships have water below them, and keep clear of each other and of the dock', () => {
  const big = (p: { x: number; z: number; face: number }) => [-3.6, -1.8, 0, 1.8, 3.6].map(u => ({ x: p.x + Math.sin(p.face) * u, z: p.z + Math.cos(p.face) * u, r: 1.5 }))
  const small = (p: { x: number; z: number; face: number }) => [-1, 1].map(u => ({ x: p.x + Math.cos(p.face) * u, z: p.z - Math.sin(p.face) * u, r: 1 }))
  const moored = [...ANCHORS.map(big), ...BOATS.map(small), big(EMPTY.ship), [{ ...EMPTY.boat, r: 1.1 }]]
  const ways = [...ANCHORS.map((_, i) => [i, big, 'import'] as const), ...BOATS.map((_, i) => [i + ANCHORS.length, small, 'merge'] as const)]
  for (const [own, body, kind] of ways) for (let t = 0; t <= 1; t += 0.01) for (const p of body(on(kind, kind === 'import' ? own : own - ANCHORS.length, t))) {
    assert.ok(height(p.x, p.z) < -0.25, `${kind} ${own} runs aground at ${p.x.toFixed(1)}, ${p.z.toFixed(1)}: ${height(p.x, p.z).toFixed(2)}`)
    if (p.x > DOCK.to) assert.ok(Math.abs(p.z - DOCK.z) > DOCK.half + p.r * 0.95, `${kind} ${own} touches the dock at ${p.x.toFixed(1)}, ${p.z.toFixed(1)}`)
    moored.forEach((o, i) => i !== own && o.forEach(q => assert.ok(Math.hypot(q.x - p.x, q.z - p.z) > q.r + p.r - 0.15, `${kind} ${own} hits ${i} at ${p.x.toFixed(1)}, ${p.z.toFixed(1)}`)))
  }
})

test('no sail stands before the plaza or a building in the first view', () => {
  const side = (p: { x: number; z: number }) => { // how far left or right of the middle of the picture
    const a = Math.atan2(HOME.look.x - HOME.x, HOME.z - HOME.look.z), dx = p.x - HOME.x, dz = HOME.z - p.z
    return Math.tan(Math.atan2(dx, dz) - a)
  }
  const land = Math.min(...BUILDINGS.map(b => side({ x: b.x - 4.4, z: b.z })), ...STONES.map(s => side({ x: s.x - 2, z: s.z })))
  // and the hut does not stand before a boat or the crates
  for (const p of [...BOATS, ...CRATES]) { const far = Math.abs(side(HUT) - side(p)) * (HOME.z - p.z); assert.ok(HUT.z < p.z || far > 2, `the hut hides ${p.x}`) }
  for (const s of [...ANCHORS, EMPTY.ship]) assert.ok(side({ x: s.x + 4, z: s.z }) < land, `a ship at ${s.x} hides something`)
})
