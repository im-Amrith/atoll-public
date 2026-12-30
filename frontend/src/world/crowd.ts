// Who walks where. No 3D: the scene only asks for positions. Everybody keeps to the right of the path and waits for others.
import { along, route, slot, wayOut, type Point, type Slot } from './map.ts'

const SPEED = 2.1, LANE = 0.55, BODY = 1, LOOK = 1.65, TURN = 9

export type Walker = Point & {
  id: string; face: number; to: string; moving: boolean; halted: boolean
  way: Step[]; past: Step[]
}
/** gx, gz: the point in the right lane. On a path only: inside a building there is one exact way. */
type Step = Point & { node?: string; path?: boolean; open?: boolean; gx?: number; gz?: number }

function lanes(from: Point, way: Step[]) {
  way.forEach((p, i) => {
    const a = way[i - 1] ?? from, b = way[i + 1] ?? p, long = Math.hypot(b.x - a.x, b.z - a.z) || 1, out = p.path ? LANE : 0
    p.gx = p.x - ((b.z - a.z) / long) * out
    p.gz = p.z + ((b.x - a.x) / long) * out
  })
}

/** Outside a building there is room to step aside. */
const roomy = (s: Slot) => !s.via.length || s.place === 'plaza' || s.place === 'beach'

export class Crowd {
  all = new Map<string, Walker>()

  /** Somebody who is there from the start, or who may not be shown walking. */
  put(id: string, to: string) {
    const s = slot(to)
    this.all.set(id, { id, x: s.x, z: s.z, face: s.face, to, moving: false, halted: false, way: [], past: [] })
  }

  /** Go there, over the paths. Somebody who is on the way turns at the next crossing. */
  send(id: string, to: string) {
    const w = this.all.get(id)!
    if (w.to === to) return
    let start: string, first: Walker['way'] = []
    if (!w.moving) {
      const from = slot(w.to)
      start = from.node
      first = wayOut(from).slice(1).map((p, i, all) => i === all.length - 1 ? { ...p, node: start, path: true } : { ...p, open: roomy(from) })
    } else {
      const ahead = w.way.findIndex(p => p.node)
      const back = w.past.findLastIndex(p => p.node)
      if (ahead >= 0) { first = w.way.slice(0, ahead + 1); start = w.way[ahead].node! }
      else { first = w.past.slice(back).reverse(); start = w.past[back].node! } // inside a building: the same way back
    }
    const end = slot(to), nodes = route(start, end.node)
    const middle: Walker['way'] = nodes.slice(1).flatMap((n, i) => along([nodes[i], n]).slice(1).map((p, k, all) => k === all.length - 1 ? { ...p, node: n, path: true } : { ...p, path: true }))
    const last: Walker['way'] = wayOut(end).reverse().slice(1).map(p => ({ ...p, open: roomy(end) }))
    w.way = [...first, ...middle, ...last].map(p => ({ ...p }))
    lanes(w, w.way)
    if (!w.moving) w.past = [{ x: w.x, z: w.z }]
    w.to = to
    w.moving = true
  }

  remove(id: string) { this.all.delete(id) }

  step(dt: number) {
    const list = [...this.all.values()]
    for (const w of list) {
      if (!w.moving || w.halted) continue
      // the next mark counts as reached when it is near, or when somebody stands on it and the one after is closer
      while (w.way.length) {
        const p = w.way[0], d = Math.hypot(p.gx! - w.x, p.gz! - w.z), q = w.way[1]
        const passed = p.path && q && Math.hypot(q.gx! - w.x, q.gz! - w.z) < Math.hypot(q.gx! - p.gx!, q.gz! - p.gz!)
        if (d > (p.path ? 0.3 : 0.07) && !(passed && d < 1.3)) break
        w.past.push(w.way.shift()!)
      }
      if (!w.way.length) { const s = slot(w.to); w.moving = false; w.x = s.x; w.z = s.z; w.past = []; continue }
      const next = w.way[0], d = Math.hypot(next.gx! - w.x, next.gz! - w.z) || 1e-6
      const dx = (next.gx! - w.x) / d, dz = (next.gz! - w.z) / d
      // step to the right around whoever is ahead, and slow down for them
      let vx = dx, vz = dz, slow = 1
      for (const o of list) {
        const ox = o.x - w.x, oz = o.z - w.z, near = Math.hypot(ox, oz)
        if (o === w || near > LOOK || near < 1e-6) continue
        const front = (ox * dx + oz * dz) / near, close = (LOOK - near) / (LOOK - BODY)
        if (front > 0.1 && (next.path || next.open)) {
          const same = o.moving && !o.halted && Math.cos(o.face - w.face) > 0.5
          if (same) slow = Math.min(slow, 1 - close * 0.9) // behind somebody who goes the same way: keep a distance
          else { vx += -dz * close * 1.3; vz += dx * close * 1.3 }
        } else if (front > 0.6) slow = Math.min(slow, 1 - close)
        if (next.path || next.open) { vx -= (ox / near) * close * 0.6; vz -= (oz / near) * close * 0.6 }
      }
      const long = Math.max(1, Math.hypot(vx, vz)), pace = Math.min(SPEED * slow * dt, d)
      w.x += (vx / long) * pace
      w.z += (vz / long) * pace
      w.face += turn(w.face, Math.atan2(vx, vz)) * Math.min(1, TURN * dt)
    }
    // two bodies never overlap. Somebody who stands does not give way
    for (let again = 0; again < 3; again++) for (let i = 0; i < list.length; i++) for (let k = i + 1; k < list.length; k++) {
      const a = list[i], b = list[k], x = b.x - a.x, z = b.z - a.z, near = Math.hypot(x, z) || 1e-6
      if (near >= BODY) continue
      const ga = gives(a), gb = gives(b), all = ga + gb
      if (!all) continue
      const push = (BODY - near) / near / all
      a.x -= x * push * ga; a.z -= z * push * ga
      b.x += x * push * gb; b.z += z * push * gb
    }
  }

  /** Turns somebody who stands still. */
  look(id: string, face: number, dt: number) {
    const w = this.all.get(id)!
    w.face += turn(w.face, face) * Math.min(1, TURN * dt)
  }
}
/** On a path one gives way. Inside a building only a little, so that nobody is pushed into a desk. */
const gives = (w: Walker) => !w.moving || w.halted ? 0 : w.way[0]?.path || w.way[0]?.open ? 1 : 0.02
export const turn = (from: number, to: number) => Math.atan2(Math.sin(to - from), Math.cos(to - from))
