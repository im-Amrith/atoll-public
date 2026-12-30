import { useLoader } from '@react-three/fiber'
import { useMemo } from 'react'
import * as THREE from 'three'
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js'
import { along, BAY, BOARD, BUILDINGS, CENTRE, height, HOME, HUT, PATHS, POST, PROPS, RESTS, shore, SLOTS, TABLE, wayOut, type Point } from './map.ts'

type Spot = { x: number; z: number; turn: number; size: number }
const KINDS: Record<string, { size: number; room: number; many: number; fits: (e: number, h: number, wood: number) => boolean; groups?: boolean; shadow?: boolean }> = {
  'pirate-kit/palm-detailed-bend': { size: 0.95, room: 1.9, many: 15, fits: e => e > 0.74 && e < 0.9, groups: true, shadow: true },
  'pirate-kit/palm-detailed-straight': { size: 0.9, room: 1.9, many: 15, fits: e => e > 0.72 && e < 0.88, groups: true, shadow: true },
  'pirate-kit/palm-bend': { size: 0.8, room: 1.8, many: 9, fits: e => e > 0.7 && e < 0.9, groups: true, shadow: true },
  'survival-kit/tree': { size: 3, room: 1.5, many: 34, fits: (e, h, w) => e < 0.76 && h > 2 && w > 0, shadow: true },
  'survival-kit/tree-tall': { size: 3, room: 1.5, many: 26, fits: (e, h, w) => e < 0.76 && h > 1.7 && w > 0.1, shadow: true },
  'pirate-kit/rocks-a': { size: 0.36, room: 1.6, many: 9, fits: (e, h) => e < 0.72 && h > 1.5, shadow: true },
  'pirate-kit/rocks-b': { size: 0.34, room: 1.6, many: 6, fits: (e, h) => e < 0.7 && h > 3, shadow: true },
  'pirate-kit/rocks-sand-a': { size: 0.34, room: 1.7, many: 12, fits: e => e > 0.93 && e < 1.05, shadow: true },
  'nature-kit/tree_oak': { size: 2.1, room: 1.5, many: 12, fits: (e, h, w) => e < 0.76 && h < 1.7 && w > -0.4, shadow: true },
  'nature-kit/stone_largeA': { size: 0.9, room: 1.1, many: 14, fits: e => e > 0.8 && e < 0.96, shadow: true },
  'pirate-kit/grass-plant': { size: 0.75, room: 0.9, many: 70, fits: e => e < 0.8 },
  'pirate-kit/grass-patch': { size: 0.7, room: 0.7, many: 110, fits: e => e < 0.79 },
  'nature-kit/flower_redA': { size: 1.9, room: 0.35, many: 70, fits: (e, h, w) => e < 0.77 && h < 1.6 && w < 0.4, groups: true },
  'nature-kit/flower_yellowB': { size: 2, room: 0.35, many: 90, fits: (e, h, w) => e < 0.77 && h < 1.8 && w < 0.8, groups: true },
  'nature-kit/flower_purpleC': { size: 2, room: 0.35, many: 70, fits: (e, h, w) => e < 0.77 && h < 1.8 && w > -0.6, groups: true },
}
const PATH_POINTS = PATHS.flatMap(([a, b]) => along([a, b]))
/** The steps beside the paths, to where somebody stands. */
const WAYS = SLOTS.flatMap(s => { const w = wayOut(s); return w.slice(1).flatMap((p, i) => [0, 0.25, 0.5, 0.75].map(t => ({ x: w[i].x + (p.x - w[i].x) * t, z: w[i].z + (p.z - w[i].z) * t }))) })

let kept: ReturnType<typeof grow> | null = null
const scatter = () => (kept ??= grow())
/** Is something tall between these two points? */
export function covered(a: Point, b: Point) {
  const spots = scatter(), dx = b.x - a.x, dz = b.z - a.z, d2 = dx * dx + dz * dz
  return NAMES.filter(n => KINDS[n].room > 1.4).flatMap(n => spots[n]).filter(s => { const t = Math.min(1, Math.max(0, ((s.x - a.x) * dx + (s.z - a.z) * dz) / d2)); return Math.hypot(a.x + dx * t - s.x, a.z + dz * t - s.z) < 1.7 }).length
}

/** Would something this tall stand before a building, a sign or a desk in the first view? */
function hides(x: number, z: number, h: number) {
  return [...BUILDINGS.map(b => ({ x: b.x, z: b.z, wide: 6, y: height(b.x, b.z) })), { x: CENTRE.x, z: CENTRE.z, wide: 8.5, y: 1.1 }, { x: -26.5, z: 5, wide: 9, y: 0.6 }].some(b => {
    const dx = HOME.x - b.x, dz = HOME.z - b.z, long = Math.hypot(dx, dz), t = ((x - b.x) * dx + (z - b.z) * dz) / (long * long)
    return t > 0 && t < 1 && Math.abs((x - b.x) * dz - (z - b.z) * dx) / long < b.wide * (1 - t) + 1.4 && b.y + (HOME.y - b.y) * t < h + 5.5
  })
}
/** The same plants for everybody: the "chance" always starts from the same number. */
function grow() {
  let seed = 41
  const random = () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647 }
  const taken: (Point & { room: number })[] = [], out: Record<string, Spot[]> = {}
  for (const [name, k] of Object.entries(KINDS)) {
    out[name] = []
    let near: Point | null = null
    for (let tries = 0; tries < 4000 && out[name].length < k.many; tries++) {
      if (k.groups && (!near || random() < 0.24)) { const t = random() * 7, r = Math.sqrt(random()) * 30; near = { x: Math.cos(t) * r, z: Math.sin(t) * r } }
      const spread = k.room * 3.2, t = random() * 7, r = Math.sqrt(random()) * 29
      const x: number = near ? near.x + (random() - 0.5) * spread : Math.cos(t) * r, z: number = near ? near.z + (random() - 0.5) * spread : Math.sin(t) * r
      const e = Math.hypot(x, z) / shore(Math.atan2(z, x)), h = height(x, z), wood = Math.sin(x * 0.31 + 2) + Math.cos(z * 0.33)
      if (!k.fits(e, h, wood)) continue
      const far = (p: Point, d: number) => Math.hypot(p.x - x, p.z - z) > d, body = Math.min(k.room, 1.2) * 0.6
      if (k.shadow && k.room > 1.4 && hides(x, z, h)) continue
      if (!far(CENTRE, 10.2 + body) || !PATH_POINTS.every(p => far(p, 1.45 + body)) || !BUILDINGS.every(b => far(b, 5.4 + body)) || !far(BOARD, 1.8 + body) || !far(BAY, BAY.r + 1 + body) || !far(HUT, 2.2 + body) || !far(TABLE, 3 + body) || !far(POST, 3 + body) || !RESTS.every(r => far(r, 1.9 + body)) || !SLOTS.every(s => far(s, 0.75 + body))) continue
      if (!SLOTS.filter(s => s.place === 'free').every(s => far(s, 1.6 + body))) continue
      if (!PROPS.every(p => far(p, p.reach + 0.2 + body)) || k.shadow && !WAYS.every(p => far(p, 0.6 + body))) continue
      if (!taken.every(p => far(p, (p.room + k.room) * 0.5))) continue
      taken.push({ x, z, room: k.room })
      out[name].push({ x, z, turn: random() * 7, size: k.size * (0.82 + random() * 0.4) })
    }
  }
  return out
}

const NAMES = Object.keys(KINDS)
export const url = (name: string) => `${import.meta.env.BASE_URL}world/${name}.glb`

/** Every kind of plant is drawn in one go, however many there are. */
export function Plants() {
  const models = useLoader(GLTFLoader, NAMES.map(url))
  const all = useMemo(() => {
    const spots = scatter(), group = new THREE.Group(), m = new THREE.Matrix4(), q = new THREE.Quaternion(), up = new THREE.Vector3(0, 1, 0)
    NAMES.forEach((name, i) => {
      models[i].scene.updateMatrixWorld(true)
      models[i].scene.traverse(o => {
        if (!(o instanceof THREE.Mesh)) return
        const many = new THREE.InstancedMesh(o.geometry, o.material, spots[name].length)
        spots[name].forEach((s, n) => many.setMatrixAt(n, m.compose(new THREE.Vector3(s.x, height(s.x, s.z) - 0.05, s.z), q.setFromAxisAngle(up, s.turn), new THREE.Vector3(s.size, s.size, s.size)).multiply(o.matrixWorld)))
        many.castShadow = !!KINDS[name].shadow; many.receiveShadow = true
        group.add(many)
      })
    })
    return group
  }, [models])
  return <primitive object={all} />
}
