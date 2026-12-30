// node --test frontend/src/world/   (ordinary node, no other tool)
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { Crowd } from './crowd.ts'
import { along, BUILDINGS, CENTRE, floor, height, HOME, NODES, PATHS, place, POST, posts, PROPS, RESTS, route, SIGN, SLOTS, slot, STONES, THINGS, wayOut } from './map.ts'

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
    for (const p of [...wayOut(a), ...along(nodes), ...wayOut(b)]) assert.ok(floor(p.x, p.z) > 0.12, `${a.id} to ${b.id} is wet at ${p.x.toFixed(1)}, ${p.z.toFixed(1)}`)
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

test('no way goes through a bench, a barrel or a boat', () => {
  const near = (line: { x: number; z: number }[], room: number) => {
    for (let i = 1; i < line.length; i++) for (let t = 0; t <= 1; t += 0.1) {
      const x = line[i - 1].x + (line[i].x - line[i - 1].x) * t, z = line[i - 1].z + (line[i].z - line[i - 1].z) * t
      for (const dx of [-1.2, 0, 1.2]) assert.ok(Math.hypot(POST.x + dx - x, POST.z - z) > room + 0.6, `the post office is too near ${x.toFixed(1)}, ${z.toFixed(1)}`)
      for (const r of RESTS) for (const p of posts(r)) assert.ok(Math.hypot(p.x - x, p.z - z) > room + 0.1, `a post at ${p.x.toFixed(1)}, ${p.z.toFixed(1)} is too near ${x.toFixed(1)}, ${z.toFixed(1)}`)
      for (const p of PROPS) assert.ok(Math.hypot(p.x - x, p.z - z) > p.reach + room, `${p.model} at ${p.x}, ${p.z} is too near ${x.toFixed(1)}, ${z.toFixed(1)}: ${Math.hypot(p.x - x, p.z - z).toFixed(2)}`)
    }
  }
  for (const [a, b] of PATHS) near(along([a, b]), 1) // half a body, and the lane to the side
  for (const s of SLOTS) near(wayOut(s), 0.5)
})

test('from the start of the view, no building and no sign hides a desk, a sign or a name board', () => {
  type P3 = [number, number, number]
  // boxes that nobody can look through: the walls and the awning of each building, and each sign
  const solid = [...BUILDINGS.map(b => ({ id: b.id, x: b.x, z: b.z, turn: b.turn, y: height(b.x, b.z), parts: [[-4.1, 4.1, 0, 2.9, -3, -2.6], [-4.4, 4.4, 2.6, 3.9, -3.2, -1], [-4.1, -3.9, 0, 2.6, -3, -0.7], [3.9, 4.1, 0, 2.6, -3, -0.7]] })),
    ...STONES.map((s, i) => ({ id: 'sign' + i, x: s.x, z: s.z, turn: 0, y: height(s.x, s.z), parts: [[-SIGN.wide / 2, SIGN.wide / 2, s.low, s.low + SIGN.high, -0.1, 0.1]] }))]
  const blocked = (own: string, [x, y, z]: P3) => solid.find(b => b.id !== own && b.parts.some(([x0, x1, y0, y1, z0, z1]) => {
    for (let t = 0.004; t < 0.75; t += 0.002) {
      const px = x + (HOME.x - x) * t - b.x, py = y + (HOME.y - y) * t - b.y, pz = z + (HOME.z - z) * t - b.z
      const u = px * Math.cos(b.turn) - pz * Math.sin(b.turn), v = px * Math.sin(b.turn) + pz * Math.cos(b.turn)
      if (u > x0 && u < x1 && py > y0 && py < y1 && v > z0 && v < z1) return true
    }
    return false
  }))?.id
  const seen: [string, string, P3][] = [
    ...SLOTS.filter(s => s.place === 'workshop' || s.place === 'library').flatMap((s): [string, string, P3][] => [0.5, 1.1].map(up => [s.id, s.id.replace(/-\d$/, ''), [s.x, floor(s.x, s.z) + s.up + up, s.z]])),
    ...STONES.flatMap((s, i): [string, string, P3][] => [-1.8, 0, 1.8].flatMap(dx => [0.15, 1.65].map((dy): [string, string, P3] => ['sign' + i, 'sign' + i, [s.x + dx, height(s.x, s.z) + s.low + dy, s.z]]))),
    ...BUILDINGS.flatMap((b): [string, string, P3][] => [-2, 2].map(dx => { const p = place(b, dx, -1.2); return [b.id + ' name', b.id, [p.x, height(b.x, b.z) + 3.6, p.z]] })),
  ]
  const hidden = seen.map(([name, own, p]) => [name, blocked(own, p)]).filter(x => x[1])
  assert.deepEqual(hidden, [])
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
