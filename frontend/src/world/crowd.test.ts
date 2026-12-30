// node --test frontend/src/world/   (ordinary node, no other tool)
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { Crowd } from './crowd.ts'
import { along, BUILDINGS, CENTRE, height, NODES, PATHS, place, route, SLOTS, slot, STONES, THINGS, wayOut } from './map.ts'

let seed = 7
const random = () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647 }
const inThing = (x: number, z: number, grow: number) => BUILDINGS.some(b => THINGS[b.kind].some(t => {
  const c = place(b, t.x, t.z), dx = x - c.x, dz = z - c.z
  const u = Math.abs(dx * Math.cos(b.turn) - dz * Math.sin(b.turn)), v = Math.abs(dx * Math.sin(b.turn) + dz * Math.cos(b.turn))
  return u < t.half[0] + grow && v < t.half[1] + grow
}))

test('every place can be reached from every other, on dry land', () => {
  for (const a of SLOTS) for (const b of SLOTS) {
    const nodes = route(a.node, b.node)
    for (const p of [...wayOut(a), ...along(nodes), ...wayOut(b)]) assert.ok(height(p.x, p.z) > 0.12, `${a.id} to ${b.id} is wet at ${p.x.toFixed(1)}, ${p.z.toFixed(1)}`)
  }
})

test('no way goes through furniture or a stone', () => {
  const lines = [...PATHS.map(([a, b]) => along([a, b])), ...SLOTS.map(wayOut)]
  for (const line of lines) for (let i = 1; i < line.length; i++) for (let t = 0; t <= 1; t += 0.05) {
    const x = line[i - 1].x + (line[i].x - line[i - 1].x) * t, z = line[i - 1].z + (line[i].z - line[i - 1].z) * t
    assert.ok(!inThing(x, z, 0.1), `furniture at ${x.toFixed(1)}, ${z.toFixed(1)}`)
    assert.ok(STONES.every(s => Math.hypot(s.x - x, s.z - z) > 1), 'a stone is in the way')
  }
})

test('slots are far enough apart for two bodies', () => {
  for (const a of SLOTS) for (const b of SLOTS) if (a !== b) assert.ok(Math.hypot(a.x - b.x, a.z - b.z) > 1.2, `${a.id} and ${b.id}`)
})

test('30 walkers for ten minutes: nobody overlaps, nobody walks through furniture, everybody arrives', () => {
  const crowd = new Crowd(), free = new Set(SLOTS.filter(s => s.id !== 'gate').map(s => s.id)), long = new Map<string, number>()
  const take = () => { const all = [...free]; const id = all[Math.floor(random() * all.length)]; free.delete(id); return id }

  for (let i = 0; i < 30 && free.size > 6; i++) crowd.put('w' + i, take())
  const leaving = new Map<string, string>()
  let closest = 9, slowest = 0, arrived = 0
  for (let n = 0; n < 600 * 30; n++) {
    for (const w of crowd.all.values()) {
      if (!w.moving && free.size && random() < 0.004) { leaving.set(w.id, w.to); crowd.send(w.id, take()); long.set(w.id, 0) }
      if (w.moving) { long.set(w.id, long.get(w.id)! + 1 / 30); slowest = Math.max(slowest, long.get(w.id)!) }
    }
    const before = [...crowd.all.values()].filter(w => w.moving).length
    crowd.step(1 / 30)
    for (const [id, old] of leaving) if (!crowd.all.get(id)!.moving) { free.add(old); leaving.delete(id) } // free only when they are really gone
    arrived += before - [...crowd.all.values()].filter(w => w.moving).length
    const all = [...crowd.all.values()]
    for (let i = 0; i < all.length; i++) {
      assert.ok(!inThing(all[i].x, all[i].z, 0), `${all[i].id} is in the furniture`)
      for (let k = i + 1; k < all.length; k++) closest = Math.min(closest, Math.hypot(all[i].x - all[k].x, all[i].z - all[k].z))
    }
  }
  console.log({ closest: +closest.toFixed(2), slowest_way_seconds: +slowest.toFixed(1), arrived })
  assert.ok(closest > 0.75, `two came as close as ${closest}`)
  assert.ok(arrived > 200 && slowest < 45, `arrived ${arrived}, slowest ${slowest}`)
})

test('somebody who is called back turns around without leaving the way', () => {
  const crowd = new Crowd()
  crowd.put('a', 'workshop-0-1')
  crowd.send('a', 'library-0')
  for (let i = 0; i < 40; i++) crowd.step(1 / 30)
  crowd.send('a', 'workshop-0-0')
  for (let i = 0; i < 30 * 40 && crowd.all.get('a')!.moving; i++) { crowd.step(1 / 30); const w = crowd.all.get('a')!; assert.ok(!inThing(w.x, w.z, 0)) }
  const w = crowd.all.get('a')!, s = slot('workshop-0-0')
  assert.ok(!w.moving && Math.hypot(w.x - s.x, w.z - s.z) < 0.01)
})
void CENTRE, NODES
