// The island as numbers: the height of the ground, the paths, the places, and the way from one to another. No 3D, so tests can check it.

export type Point = { x: number; z: number }
/** Where one character can be. The way in goes from the path node through `via`, so nobody walks through a desk. */
export type Slot = Point & { id: string; place: Place; face: number; up: number; node: string; via: Point[]; owner?: number }
export type Place = 'plaza' | 'library' | 'workshop' | 'free' | 'beach' | 'gate' | 'boat' | 'table' | 'post'

const smooth = (a: number, b: number, x: number) => { const t = Math.min(1, Math.max(0, (x - a) / (b - a))); return t * t * (3 - 2 * t) }
const mix = (a: number, b: number, t: number) => a + (b - a) * t

export const R = 28.5
/** Where the camera starts, and what it looks at. The tests check from here that nothing hides a desk or a sign. */
export const HOME = { x: 0.4, y: 17, z: 45.5, look: { x: -2.5, y: 0.3, z: -4 } }
/** How far the beach reaches in this direction. */
export const shore = (t: number) => R * (1 + 0.09 * Math.sin(2 * t + 0.6) + 0.06 * Math.sin(3 * t + 2.1) + 0.025 * Math.sin(7 * t))

const HILLS = [[-11, -18.5, 5.2, 5.2], [0.5, -21, 7, 5.2], [12.5, -17.5, 4.8, 4.6], [-23, -9.5, 2.2, 3.4], [24, -8, 2.2, 3.2]]
/** Buildings and the plaza stand on level ground. */
const LEVEL = [[0, 3, 10, 1.1], [-14.6, -3.4, 5.6, 1.35], [0, -11, 4.8, 1.35], [13.6, -6.4, 5, 1.35], [19.2, 5, 5, 1.15], [-19.4, 4.2, 1.6, 0.9]]
/** A small bay on the left, where the ships come in. */
export const BAY = { x: -27.4, z: 4.4, r: 6.6 }

/** The dock: from the beach into the bay, along x. `up` is how high its boards are. */
export const DOCK = { from: -19.3, to: -34, z: 4.1, half: 1.4, up: 0.62 }
const WALK = 4.55 // the middle of the way on it. The crates stand beside it
/** Where ships lie, which way their front looks, and how they come in: from far out, past `by`. Large ones first: the dock, then at anchor. */
type Mooring = Point & { face: number; from: Point; by: Point }
export const ANCHORS: Mooring[] = [
  { x: -29.3, z: 1, face: Math.PI / 2, from: { x: -92, z: -6 }, by: { x: -48, z: 1 } },
  { x: -39.5, z: -5.5, face: 1.2, from: { x: -96, z: -30 }, by: { x: -56, z: -12 } },
  { x: -41, z: -13.5, face: 1.1, from: { x: -92, z: -48 }, by: { x: -58, z: -24 } },
]
export const BOATS: Mooring[] = [-23.4, -28, -32.6].map((x, i) => ({ x, z: 7.1, face: Math.PI, from: { x: -74, z: 34 + i * 5 }, by: { x: x - 4.6, z: 15 } }))
/** Two moored ships that never sail. They are scenery, and say that they are empty. */
export const EMPTY = { ship: { x: -31.5, z: -16, face: 0.9 }, boat: { x: -23, z: 2.1, face: -Math.PI / 2 } }
export const HUT = { x: -20.2, z: 0.5, turn: 0.55 }

export function height(x: number, z: number): number {
  const e = Math.hypot(x, z) / shore(Math.atan2(z, x))
  let h = e < 1 ? mix(1.05, 0, smooth(0.76, 1, e)) : mix(0, -4.5, smooth(1, 1.5, e))
  if (e < 1) {
    let up = 0.16 * Math.sin(x * 0.34 + 1) * Math.cos(z * 0.29)
    for (const [a, b, top, wide] of HILLS) up += top * Math.exp(-((x - a) ** 2 + (z - b) ** 2) / (wide * wide))
    h += up * smooth(1, 0.8, e)
    for (const [a, b, r, level] of LEVEL) h = mix(level, h, smooth(r, r + 4.5, Math.hypot(x - a, z - b)))
  }
  const wet = smooth(BAY.r + 2.2, BAY.r - 2, Math.hypot(x - BAY.x, z - BAY.z))
  return wet ? mix(h, Math.min(h, -2.2), wet) : h
}

// Buildings: a wooden floor, with a front that is open towards `turn`

export type Building = Point & { id: string; kind: 'library' | 'workshop'; turn: number; wide: number; deep: number; owner?: number }
export const DECK = 0.16
export const BUILDINGS: Building[] = [
  { id: 'library', kind: 'library', x: -14.6, z: -3.4, turn: 0.5, wide: 8, deep: 6 },
  { id: 'workshop-0', kind: 'workshop', x: 0, z: -11, turn: 0, wide: 8, deep: 6, owner: 0 },
  { id: 'workshop-1', kind: 'workshop', x: 13.6, z: -6.4, turn: -0.5, wide: 8, deep: 6, owner: 1 },
  { id: 'workshop-2', kind: 'workshop', x: 19.2, z: 5, turn: -0.85, wide: 8, deep: 6, owner: 2 },
]
/** From a building's own floor to the island. Its front looks along +z before it is turned. */
export const place = (b: Building, x: number, z: number): Point => ({ x: b.x + x * Math.cos(b.turn) + z * Math.sin(b.turn), z: b.z - x * Math.sin(b.turn) + z * Math.cos(b.turn) })

/** What a foot stands on. */
export function floor(x: number, z: number): number {
  const ground = height(x, z)
  if (x < DOCK.from && x > DOCK.to && Math.abs(z - DOCK.z) < DOCK.half + 0.1) return Math.max(ground, DOCK.up)
  if (x < DOCK.from && BOATS.some(b => far(b, { x, z }) < 1.6)) return 0.3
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

export const CENTRE: Point = { x: 0, z: 3 }
const RING = 8.8
const ring = (i: number): Point => ({ x: CENTRE.x + RING * Math.sin((i * Math.PI) / 4), z: CENTRE.z + RING * Math.cos((i * Math.PI) / 4) })
const front = (i: number) => place(BUILDINGS[i], 0, 4.3)

export const NODES: Record<string, Point> = {
  ...Object.fromEntries(Array.from({ length: 8 }, (_, i) => ['ring' + i, ring(i)])), // 0 is towards the sea in front, 2 is right, 6 is left
  library: front(0), 'workshop-0': front(1), 'workshop-1': front(2), 'workshop-2': front(3),
  ...Object.fromEntries(BOATS.map((b, i) => ['pier' + i, { x: b.x, z: WALK }])),
  dock: { x: -19.2, z: 4.4 }, west: { x: -12.4, z: 10.4 }, south: { x: 0.4, z: 16.4 }, gate: { x: 2.2, z: 23.4 }, east: { x: 9.8, z: 16.2 }, cove: { x: 19, z: 13.8 }, grove: { x: -9.4, z: 18 }, hill: { x: -8.2, z: -9.6 },
}
/** Two nodes, and how far the path bends to the side between them. */
export const PATHS: [string, string, number][] = [
  ...Array.from({ length: 8 }, (_, i) => ['ring' + i, 'ring' + ((i + 1) % 8), -0.67] as [string, string, number]),
  ['ring6', 'library', 0.3], ['ring7', 'west', -0.4], ['ring0', 'south', 0.4], ['ring4', 'workshop-0', 0], ['ring3', 'workshop-1', -0.3], ['ring2', 'workshop-2', 0.5], ['ring5', 'hill', 0.4], ['hill', 'workshop-0', -0.5],
  ['dock', 'pier0', 0], ['pier0', 'pier1', 0], ['pier1', 'pier2', 0],
  ['library', 'dock', 0.4], ['west', 'dock', 0.8], ['west', 'grove', -0.8], ['grove', 'south', 0.8], ['south', 'gate', -0.6], ['south', 'east', 0.7], ['east', 'cove', 0.9], ['cove', 'workshop-2', 0.4], ['workshop-0', 'workshop-1', -0.9],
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
/** The decision signs stand in three rows and look towards the start of the view: 3, 2 and 3. */
export const STONES: (Point & { face: number; low: number })[] = [[-4.2, -4], [0, -4], [4.2, -4], [-2.1, 0], [2.1, 0], [-4.2, 4], [0, 4], [4.2, 4]].map(([x, z]) => ({ x: CENTRE.x + x, z: CENTRE.z + z, face: 0, low: 1.45 - z * 0.14 }))
/** `low` is how high the lower edge hangs. The rows at the back hang higher, so every sign can be read. */
export const SIGN = { wide: 3.95, high: 1.8 }
/** The board that opens the full list. */
export const BOARD: Point = { x: -7.2, z: 15 }

/** The round table, where two AIs sit whose decisions disagree. */
export const TABLE: Point = { x: 12.6, z: 11.9 }
/** Where AIs sleep: under a roof or in a hammock. The posts stand on both sides of the way in. */
export type Rest = Point & { kind: 'hut' | 'hammock'; face: number }
export const RESTS: Rest[] = Array.from({ length: 12 }, (_, i) => {
  const t = i < 6 ? 1.74 + i * 0.145 : 1.3 - (i - 6) * 0.145, far_ = shore(t) * 0.885, at = { x: Math.cos(t) * far_, z: Math.sin(t) * far_ }
  return { ...at, kind: i % 2 ? 'hammock' : 'hut', face: Math.atan2(at.x, at.z) }
})
export const posts = (r: Rest): Point[] => (r.kind === 'hut' ? [[-1.25, -1.1], [1.25, -1.1], [-1.25, 1.1], [1.25, 1.1]] : [[-1.45, 0], [1.45, 0]])
  .map(([u, v]) => ({ x: r.x + u * Math.cos(r.face) + v * Math.sin(r.face), z: r.z - u * Math.sin(r.face) + v * Math.cos(r.face) }))

/** The post office, where AIs that write to each other go. */
export const POST: Point = { x: -12.6, z: 6.5 }

export const SLOTS: Slot[] = [
  ...BUILDINGS.flatMap(b => THINGS[b.kind].filter(t => t.kind !== 'shelf').map((t, i): Slot => {
    const at = place(b, t.x, t.z - 1), side = t.x + 1.17
    return { id: `${b.id}-${i}`, place: b.kind, ...at, face: b.turn, up: b.kind === 'workshop' ? 0.44 : 0.06, node: b.id, owner: b.owner,
      via: [place(b, side, 2.65), place(b, side, t.z - 1)] }
  })),
  ...STONES.map((s, i): Slot => { // in front of a sign. The way out goes along the row, between two rows of signs
    const side = s.x || 1, first = i > 4, lane = s.z + 2.6
    return { id: `plaza-${i}`, place: 'plaza', x: s.x, z: s.z + 1.5, face: Math.PI, up: 0, node: first ? ['ring7', 'ring0', 'ring1'][i - 5] : side < 0 ? 'ring6' : 'ring2',
      via: first ? [] : [{ x: Math.sign(side) * 7.4, z: lane }, { x: s.x, z: lane }] }
  }),
  ...RESTS.map((r, i): Slot => { // along the beach in front, on both sides of the way in
    const node = ['south', 'grove', 'west', 'gate', 'east', 'cove'].reduce((a, b) => (far(NODES[a], r) <= far(NODES[b], r) ? a : b))
    return { id: `beach-${i}`, place: 'beach', x: r.x, z: r.z, face: r.face, up: r.kind === 'hammock' ? 0.5 : 0.1, node, via: [{ x: r.x - Math.sin(r.face) * 1.9, z: r.z - Math.cos(r.face) * 1.9 }] }
  }),
  ...BOATS.map((b, i): Slot => ({ id: `boat-${i}`, place: 'boat', x: b.x, z: b.z, face: 0.35, up: 0, node: 'pier' + i, via: [] })),
  ...[0, 1].map((i): Slot => ({ id: `table-${i}`, place: 'table', x: TABLE.x + (i ? 1.75 : -1.75), z: TABLE.z, face: i ? -Math.PI / 2 : Math.PI / 2, up: 0, node: 'east', via: [{ x: TABLE.x + (i ? 1.75 : -1.75), z: TABLE.z + 2 }] })),
  ...[-1.5, 0, 1.5].map((x, i): Slot => ({ id: `post-${i}`, place: 'post', x: POST.x + x, z: POST.z + 1.7, face: Math.PI, up: 0, node: 'west', via: [] })),
  ...[3, 1.6, 4.4].map((x, i): Slot => ({ id: i ? `gate-${i}` : 'gate', place: 'gate', x, z: 25.2, face: Math.PI, up: 0, node: 'gate', via: [] })),
]
// more lookouts beside the paths, wherever there is room
for (const [a, b] of PATHS) if (!b.startsWith('pier') && !(a.startsWith('ring') && b.startsWith('ring'))) for (const t of [2, 5, 8]) for (const side of [-2.1, 2.1]) {
  const line = curve(a, b), p = line[t], q = line[t + 1], d = far(p, q), at = { x: p.x - ((q.z - p.z) / d) * side, z: p.z + ((q.x - p.x) / d) * side }
  const clear = far(CENTRE, at) > RING + 1.6 && height(at.x, at.z) > 0.3 && far(BOARD, at) > 2 && far(POST, at) > 3 && BUILDINGS.every(x => far(x, at) > 6) && SLOTS.every(s => far(s, at) > 1.9) && PATHS.every(([c, e]) => curve(c, e).every(x => far(x, at) > 1.7))
  if (clear) SLOTS.push({ id: `free-${SLOTS.filter(s => s.place === 'free').length}`, place: 'free', ...at, face: towards(at, p), up: 0, node: t < 5 ? a : b, via: [] })
}
/** Things outside the buildings: model, turn, size, and how far it reaches. Nobody walks through them and nothing grows there. */
export type Prop = Point & { model: string; turn: number; size: number; reach: number }
export const PROPS: Prop[] = ([
  ['furniture-kit/tableRound', TABLE.x, TABLE.z, 0, 2.3, 1],
  ['survival-kit/signpost', 4.6, 21.6, -0.5, 3.4, 0.35], ['pirate-kit/barrel', -9.7, -6.9, 0.4, 0.7, 0.5], ['pirate-kit/chest', 24, 1.2, -0.7, 0.75, 0.6],
  ['furniture-kit/bench', -3, 13.6, 2.4, 2.2, 0.8], ['furniture-kit/bench', 7, 13, -2.5, 2.2, 0.8], ['survival-kit/campfire-pit', 14.2, 18.6, 0, 3.6, 0.6], ['survival-kit/tree-log', 15.3, 19.8, 0.6, 2.2, 0.6],
  ['pirate-kit/crate', -20.6, -2.1, 0.5, 0.8, 0.55], ['pirate-kit/barrel', -21.7, -1.4, 0, 0.62, 0.45], ['pirate-kit/barrel', -21.6, -2.4, 1, 0.55, 0.42], ['pirate-kit/crate', -20.6, 9.4, 1.2, 0.7, 0.5],
] as [string, number, number, number, number, number][]).map(([model, x, z, turn, size, reach]) => ({ model, x, z, turn, size, reach }))

export const slot = (id: string) => SLOTS.find(s => s.id === id)!

/** Every point between a slot and its node, slot first. */
export const wayOut = (s: Slot): Point[] => [{ x: s.x, z: s.z }, ...[...s.via].reverse(), NODES[s.node]]
/** The points along the paths, from node to node. */
export const along = (nodes: string[]): Point[] => nodes.slice(1).flatMap((n, i) => curve(nodes[i], n).slice(i ? 1 : 0))
