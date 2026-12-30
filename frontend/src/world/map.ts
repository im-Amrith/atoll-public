// The island as numbers: the height of the ground, the paths, the places, and the way from one to another. No 3D, so tests can check it.

export type Point = { x: number; z: number }
/** Where one character can be. The way in goes from the path node through `via`, so nobody walks through a desk. */
export type Slot = Point & { id: string; place: Place; face: number; up: number; node: string; via: Point[]; owner?: number }
export type Place = 'plaza' | 'library' | 'workshop' | 'free' | 'beach' | 'gate'

const smooth = (a: number, b: number, x: number) => { const t = Math.min(1, Math.max(0, (x - a) / (b - a))); return t * t * (3 - 2 * t) }
const mix = (a: number, b: number, t: number) => a + (b - a) * t

export const R = 27
/** How far the beach reaches in this direction. */
export const shore = (t: number) => R * (1 + 0.09 * Math.sin(2 * t + 0.6) + 0.06 * Math.sin(3 * t + 2.1) + 0.025 * Math.sin(7 * t))

const HILLS = [[-10, -15.5, 5.4, 5.2], [1, -18.5, 7.4, 5.6], [11.5, -15.5, 4.6, 4.6], [-21, -9, 2.4, 3.6], [22, -9, 2.2, 3.4]]
/** Buildings and the plaza stand on level ground. */
const LEVEL = [[0, 1, 7, 1.1], [-14, -1.5, 5.6, 1.35], [13.6, -4.4, 5, 1.35], [14.6, 6.4, 5, 1.15]]

export function height(x: number, z: number): number {
  const e = Math.hypot(x, z) / shore(Math.atan2(z, x))
  let h = e < 1 ? mix(1.05, 0, smooth(0.76, 1, e)) : mix(0, -4.5, smooth(1, 1.5, e))
  if (e < 1) {
    let up = 0.16 * Math.sin(x * 0.34 + 1) * Math.cos(z * 0.29)
    for (const [a, b, top, wide] of HILLS) up += top * Math.exp(-((x - a) ** 2 + (z - b) ** 2) / (wide * wide))
    h += up * smooth(1, 0.8, e)
    for (const [a, b, r, level] of LEVEL) h = mix(level, h, smooth(r, r + 4.5, Math.hypot(x - a, z - b)))
  }
  return h
}

// Buildings: a wooden floor, with a front that is open towards `turn`

export type Building = Point & { id: string; kind: 'library' | 'workshop'; turn: number; wide: number; deep: number; owner?: number }
export const DECK = 0.16
export const BUILDINGS: Building[] = [
  { id: 'library', kind: 'library', x: -14, z: -1.8, turn: 0.5, wide: 8, deep: 6 },
  { id: 'workshop-0', kind: 'workshop', x: 13.6, z: -4.6, turn: -0.5, wide: 8, deep: 6, owner: 0 },
  { id: 'workshop-1', kind: 'workshop', x: 14.8, z: 6.2, turn: -0.75, wide: 8, deep: 6, owner: 1 },
]
/** From a building's own floor to the island. Its front looks along +z before it is turned. */
export const place = (b: Building, x: number, z: number): Point => ({ x: b.x + x * Math.cos(b.turn) + z * Math.sin(b.turn), z: b.z - x * Math.sin(b.turn) + z * Math.cos(b.turn) })

/** What a foot stands on. */
export function floor(x: number, z: number): number {
  const ground = height(x, z)
  for (const b of BUILDINGS) {
    const dx = x - b.x, dz = z - b.z, c = Math.cos(b.turn), s = Math.sin(b.turn)
    const u = Math.abs(dx * c - dz * s), v = Math.abs(dx * s + dz * c)
    if (u < b.wide / 2 && v < b.deep / 2) return Math.max(ground, height(b.x, b.z) + DECK)
  }
  return ground
}

// Furniture that nobody walks through: centre in the building, and half sizes

export type Thing = { kind: 'desk' | 'reading' | 'shelf'; x: number; z: number; half: [number, number] }
export const THINGS: Record<Building['kind'], Thing[]> = {
  library: [{ kind: 'reading', x: -2.5, z: 1.15, half: [0.62, 0.36] }, { kind: 'reading', x: 0, z: 1.15, half: [0.62, 0.36] }, { kind: 'reading', x: 2.5, z: 1.15, half: [0.62, 0.36] },
    { kind: 'shelf', x: 0, z: -2.65, half: [3.4, 0.3] }],
  workshop: [{ kind: 'desk', x: -2.3, z: 0.3, half: [0.66, 0.36] }, { kind: 'desk', x: 0, z: 0.3, half: [0.66, 0.36] }, { kind: 'desk', x: 2.3, z: 0.3, half: [0.66, 0.36] }],
}

// Paths

export const CENTRE: Point = { x: 0, z: 1 }
const ring = (i: number): Point => ({ x: CENTRE.x + 5.3 * Math.sin((i * Math.PI) / 4), z: CENTRE.z + 5.3 * Math.cos((i * Math.PI) / 4) })
const front = (i: number) => place(BUILDINGS[i], 0, 4.3)

export const NODES: Record<string, Point> = {
  ...Object.fromEntries(Array.from({ length: 8 }, (_, i) => ['ring' + i, ring(i)])), // 0 is towards the sea in front, 2 is right, 6 is left
  library: front(0), 'workshop-0': front(1), 'workshop-1': front(2),
  west: { x: -10.2, z: 9 }, south: { x: 0.6, z: 13.4 }, gate: { x: 2.4, z: 21.6 }, east: { x: 8.4, z: 14.2 }, grove: { x: -15.5, z: 11.5 }, hill: { x: -3.6, z: -9.2 }, pass: { x: 6.6, z: -9.4 }, cove: { x: 19.2, z: 12.6 },
}
/** Two nodes, and how far the path bends to the side between them. */
export const PATHS: [string, string, number][] = [
  ...Array.from({ length: 8 }, (_, i) => ['ring' + i, 'ring' + ((i + 1) % 8), -0.42] as [string, string, number]),
  ['ring6', 'library', 0.5], ['ring7', 'west', -0.5], ['ring0', 'south', 0.6], ['ring3', 'workshop-0', -0.4], ['ring2', 'workshop-1', 0.6], ['ring4', 'hill', 0.5], ['hill', 'pass', 0.9], ['pass', 'workshop-0', 0.9],
  ['library', 'west', 0.9], ['west', 'south', 1.4], ['south', 'gate', -0.7], ['south', 'east', 0.7], ['east', 'workshop-1', 0.6], ['west', 'grove', 0.4], ['east', 'cove', 0.9], ['cove', 'workshop-1', 0.3],
]
const STEPS = 10
/** The points of one path, in order. */
export function curve(from: string, to: string): Point[] {
  const p = PATHS.find(([a, b]) => a === from && b === to || a === to && b === from)!
  const [a, b, bend] = [NODES[p[0]], NODES[p[1]], p[2]], dx = b.x - a.x, dz = b.z - a.z, long = Math.hypot(dx, dz)
  const out = Array.from({ length: STEPS + 1 }, (_, i) => { const t = i / STEPS, side = Math.sin(t * Math.PI) * bend; return { x: a.x + dx * t + (dz / long) * side, z: a.z + dz * t - (dx / long) * side } })
  return p[0] === from ? out : out.reverse()
}
const far = (a: Point, b: Point) => Math.hypot(a.x - b.x, a.z - b.z)

/** The nodes on the shortest way. */
export function route(from: string, to: string): string[] {
  const cost: Record<string, number> = { [from]: 0 }, back: Record<string, string> = {}, open = new Set([from])
  while (open.size) {
    const at = [...open].reduce((a, b) => (cost[a] <= cost[b] ? a : b))
    if (at === to) break
    open.delete(at)
    for (const [a, b] of PATHS) {
      const next = a === at ? b : b === at ? a : ''
      if (!next) continue
      const total = cost[at] + far(NODES[at], NODES[next])
      if (total < (cost[next] ?? Infinity)) { cost[next] = total; back[next] = at; open.add(next) }
    }
  }
  const out = [to]
  while (out[0] !== from) out.unshift(back[out[0]])
  return out
}

// Where one can stand

const towards = (a: Point, b: Point) => Math.atan2(b.x - a.x, b.z - a.z)
/** The decision stones stand in a circle, looking out. */
export const STONES: (Point & { face: number })[] = Array.from({ length: 8 }, (_, i) => { const t = (i * Math.PI) / 4 + Math.PI / 8; return { x: CENTRE.x + 2.5 * Math.sin(t), z: CENTRE.z + 2.5 * Math.cos(t), face: t } })

export const SLOTS: Slot[] = [
  ...BUILDINGS.flatMap((b, n) => THINGS[b.kind].filter(t => t.kind !== 'shelf').map((t, i): Slot => {
    const at = place(b, t.x, t.z - 1), side = t.x + 1.17
    return { id: `${b.id}-${i}`, place: b.kind, ...at, face: b.turn, up: b.kind === 'workshop' ? 0.44 : 0.06, node: ['library', 'workshop-0', 'workshop-1'][n], owner: b.owner,
      via: [place(b, side, 2.65), place(b, side, t.z - 1)] }
  })),
  ...STONES.map((s, i): Slot => { // in front of a stone, between it and the ring
    const at = { x: CENTRE.x + 3.75 * Math.sin(s.face), z: CENTRE.z + 3.75 * Math.cos(s.face) }
    return { id: `plaza-${i}`, place: 'plaza', ...at, face: s.face + Math.PI, up: 0, node: 'ring' + i, via: [] }
  }),
  ...([['west', -11.6, 11.6], ['grove', -18.4, 8.6], ['south', -1.9, 15.6], ['east', 8.6, 17], ['cove', 21.2, 13.4], ['hill', -4.6, -7.1], ['pass', 7.6, -7.3], ['gate', -0.4, 22.6], ['west', -8, 10.9], ['grove', -13.2, 13.9], ['cove', 19.6, 15], ['gate', 5.2, 21.8]] as [string, number, number][])
    .map(([node, x, z], i): Slot => ({ id: `free-${i}`, place: 'free', x, z, face: towards({ x: 0, z: 0 }, { x, z }), up: 0, node, via: [] })),
  ...Array.from({ length: 12 }, (_, i): Slot => { // along the beach on the left, each reached from the nearest crossing
    const t = 1.78 + i * 0.118, far_ = shore(t) * 0.89, at = { x: Math.cos(t) * far_, z: Math.sin(t) * far_ }
    const node = ['south', 'grove', 'west', 'gate'].reduce((a, b) => (far(NODES[a], at) <= far(NODES[b], at) ? a : b))
    return { id: `beach-${i}`, place: 'beach', ...at, face: Math.atan2(at.x, at.z), up: 0, node, via: [] }
  }),
  { id: 'gate', place: 'gate', x: 3.4, z: 24.2, face: Math.PI, up: 0, node: 'gate', via: [] },
]
// more lookouts beside the paths, wherever there is room
for (const [a, b] of PATHS) for (const t of [3, 7]) for (const side of [-2.1, 2.1]) {
  const line = curve(a, b), p = line[t], q = line[t + 1], d = far(p, q), at = { x: p.x - ((q.z - p.z) / d) * side, z: p.z + ((q.x - p.x) / d) * side }
  const clear = far(CENTRE, at) > 7.6 && height(at.x, at.z) > 0.3 && BUILDINGS.every(x => far(x, at) > 6) && SLOTS.every(s => far(s, at) > 2) && PATHS.every(([c, e]) => curve(c, e).every(x => far(x, at) > 1.7))
  if (clear) SLOTS.push({ id: `free-${SLOTS.filter(s => s.place === 'free').length}`, place: 'free', ...at, face: towards(at, p), up: 0, node: t < 5 ? a : b, via: [] })
}
export const slot = (id: string) => SLOTS.find(s => s.id === id)!

/** Every point between a slot and its node, slot first. */
export const wayOut = (s: Slot): Point[] => [{ x: s.x, z: s.z }, ...[...s.via].reverse(), NODES[s.node]]
/** The points along the paths, from node to node. */
export const along = (nodes: string[]): Point[] => nodes.slice(1).flatMap((n, i) => curve(nodes[i], n).slice(i ? 1 : 0))
