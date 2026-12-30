import { useLoader } from '@react-three/fiber'
import { useMemo } from 'react'
import * as THREE from 'three'
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js'
import { BOARD, BUILDINGS, DECK, height, PROPS, THINGS, type Building } from './map.ts'
import { url } from './Plants'
import { inWorkshop } from './story.ts'

type Piece = [model: string, x: number, y: number, z: number, turn?: number, size?: number]
const F = 'furniture-kit/', back = -2.86
const row = (n: number, step: number, make: (x: number, i: number) => Piece): Piece[] => Array.from({ length: n }, (_, i) => make((i - (n - 1) / 2) * step, i))

const SHARED = (b: Building): Piece[] => [
  ...row(4, 2, (x, i) => [F + (i % 3 ? 'wall' : 'wallWindow'), x, 0, back]),
  [F + 'wall', -b.wide / 2 + 0.06, 0, back + 1.1, Math.PI / 2], [F + 'wall', b.wide / 2 - 0.06, 0, back + 1.1, Math.PI / 2],
]
const LIBRARY: Piece[] = [
  ...row(4, 1.66, x => [F + 'bookcaseClosedWide', x, 0, -2.5]),
  [F + 'rugRectangle', 0, 0.01, 0.3, 0, 3.6],
  ...THINGS.library.filter(t => t.kind === 'reading').map((t): Piece => [F + 'tableCoffee', t.x, 0, t.z, 0, 1.75]),
  [F + 'pottedPlant', -3.6, 0, -0.9], [F + 'pottedPlant', 3.6, 0, -0.9], [F + 'lampRoundTable', -3.4, 1.58, -2.5, 0, 1.6],
]
const BOOKS: Piece[] = [-2.75, -2.35, -1.05, -0.65, 0.6, 1.0, 2.25, 2.7].flatMap((x, i) => [0.12, 0.64, 1.13].filter((_, k) => (i * 3 + k) % 5 !== 0).map((y, k): Piece => [F + 'books', x + k * 0.03, y, -2.42, 0, 2.3]))
const WORKSHOP: Piece[] = [
  [F + 'rugRound', 0, 0.01, 1.95, 0, 2],
  ...THINGS.workshop.flatMap((t): Piece[] => [[F + 'desk', t.x, 0, t.z, Math.PI, 1.6], [F + 'laptop', t.x, 0.61, t.z - 0.06, Math.PI, 1.9]]),
  [F + 'bookcaseOpen', 3.3, 0, -2.4, 0, 1.8], [F + 'plantSmall1', -2.75, 0.61, 0.38, 0, 2], [F + 'pottedPlant', -3.6, 0, 0.1], [F + 'plantSmall1', 2.75, 0.61, 0.38, 0, 2],
]
const OUTSIDE: Piece[] = PROPS.map(p => [p.model, p.x, p.model.includes('boat') ? 0.1 : 0, p.z, p.turn, p.size])
const ALL = [...SHARED(BUILDINGS[0]), ...LIBRARY, ...BOOKS, ...WORKSHOP, ...OUTSIDE]
const NAMES = [...new Set(ALL.map(p => p[0]))]

function stripes(a: string, b: string) {
  const c = document.createElement('canvas'); c.width = 256; c.height = 8
  const g = c.getContext('2d')!
  for (let i = 0; i < 8; i++) { g.fillStyle = i % 2 ? a : b; g.fillRect(i * 32, 0, 32, 8) }
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8
  return t
}
export { board as sign }
function board(text: string) {
  const c = document.createElement('canvas'); c.width = 1024; c.height = 192
  const g = c.getContext('2d')!
  g.fillStyle = '#fff6e2'; g.fillRect(0, 0, 1024, 192); g.fillStyle = '#0b3954'; g.textAlign = 'center'; g.textBaseline = 'middle'
  let size = 112
  do g.font = `600 ${size -= 4}px "Segoe UI", system-ui, sans-serif`; while (g.measureText(text).width > 940)
  g.fillText(text, 512, 102)
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8
  return t
}

/** A floor, three walls and an awning over the back half, so that everybody inside can be seen. */
function House({ b, title, parts }: { b: Building; title: string; parts: THREE.Object3D }) {
  const y = height(b.x, b.z) + DECK, library = b.kind === 'library'
  const [cloth, sign] = useMemo(() => [library ? stripes('#4f8fc0', '#f7f1e3') : stripes(['#f0b64a', '#ef8a5b', '#62b59a'][b.owner! % 3], '#f9f1e0'), board(title)], [title, library, b.owner])
  return (
    <group position={[b.x, y, b.z]} rotation-y={b.turn}>
      <mesh position-y={-0.32} castShadow receiveShadow><boxGeometry args={[b.wide + 0.3, 0.64, b.deep + 0.3]} /><meshStandardMaterial color="#d9a066" roughness={1} /></mesh>
      <mesh position={[0, -0.12, b.deep / 2 + 0.45]} receiveShadow><boxGeometry args={[2.6, 0.12, 0.7]} /><meshStandardMaterial color="#c98d55" roughness={1} /></mesh>
      <primitive object={parts} />
      <group position={[0, 2.98, -2.15]} rotation-x={0.17}>
        <mesh castShadow receiveShadow><boxGeometry args={[b.wide + 0.7, 0.1, 2.1]} /><meshStandardMaterial map={cloth} roughness={0.9} /></mesh>
        <mesh position={[0, -0.1, 1.05]} castShadow><boxGeometry args={[b.wide + 0.7, 0.28, 0.06]} /><meshStandardMaterial map={cloth} roughness={0.9} /></mesh>
      </group>
      {[-1, 1].map(s => <mesh key={s} position={[s * (b.wide / 2 - 0.12), 1.35, -1.2]} castShadow><cylinderGeometry args={[0.09, 0.1, 2.75, 8]} /><meshStandardMaterial color="#a9683f" roughness={1} /></mesh>)}
      <group position={[0, 3.45, -1.25]} rotation-x={-0.2}>
        <mesh castShadow><boxGeometry args={[4.5, 0.84, 0.1]} /><meshStandardMaterial color="#a9683f" roughness={1} /></mesh>
        <mesh position-z={0.056}><planeGeometry args={[4.26, 0.68]} /><meshStandardMaterial map={sign} roughness={1} /></mesh>
      </group>
      {!library && THINGS.workshop.map(t => <mesh key={t.x} position={[t.x, 0.21, t.z - 1]} castShadow receiveShadow><cylinderGeometry args={[0.5, 0.54, 0.42, 20]} /><meshStandardMaterial color="#5b9bc9" roughness={1} /></mesh>)}
      {library && THINGS.library.filter(t => t.kind === 'reading').map(t => <OpenBook key={t.x} x={t.x} z={t.z} />)}
    </group>
  )
}
const OpenBook = ({ x, z }: { x: number; z: number }) => <group position={[x, 0.44, z - 0.1]}>{[-1, 1].map(s => (
  <mesh key={s} position-x={s * 0.19} rotation-z={s * 0.16} castShadow><boxGeometry args={[0.38, 0.05, 0.5]} /><meshStandardMaterial color="#fffaf0" roughness={1} /></mesh>))}
  <mesh position-y={-0.035}><boxGeometry args={[0.82, 0.03, 0.56]} /><meshStandardMaterial color="#c8553d" roughness={1} /></mesh></group>

const names = (all: string[]) => all.length ? `${all.join(' and ')}’s workshop` : 'Free workshop'
export const nameOf = (b: Building, all: string[]) => b.kind === 'library' ? 'Library' : names(inWorkshop(all, b.owner!))

/** The board next to the plaza. It opens the full list. */
function Board() {
  const sign = useMemo(() => board('All decisions'), []), y = height(BOARD.x, BOARD.z)
  return <group position={[BOARD.x, y, BOARD.z]} rotation-y={0.3}>
    {[-1.1, 1.1].map(x => <mesh key={x} position={[x, 0.85, 0]} castShadow><cylinderGeometry args={[0.08, 0.1, 1.8, 8]} /><meshStandardMaterial color="#a9683f" roughness={1} /></mesh>)}
    <mesh position={[0, 1.25, 0.02]} castShadow><boxGeometry args={[2.7, 1.25, 0.1]} /><meshStandardMaterial color="#c98d55" roughness={1} /></mesh>
    <mesh position={[0, 1.62, 0.08]}><planeGeometry args={[2.4, 0.45]} /><meshStandardMaterial map={sign} roughness={1} /></mesh>
    {[-0.8, 0, 0.8].map((x, i) => <mesh key={x} position={[x, 1.05, 0.08]} rotation-z={(i - 1) * 0.05}><planeGeometry args={[0.6, 0.48]} /><meshStandardMaterial color={['#fff6e2', '#e9f6f7', '#fff0ea'][i]} roughness={1} /></mesh>)}
  </group>
}

export function Buildings({ owners }: { owners: string[] }) {
  const models = useLoader(GLTFLoader, NAMES.map(url))
  const make = useMemo(() => {
    const by = new Map(NAMES.map((n, i) => [n, models[i].scene]))
    return (pieces: Piece[], ground = false) => {
      const g = new THREE.Group()
      for (const [name, x, y, z, turn = 0, size = 2] of pieces) {
        // the furniture kit measures from a corner, so put every piece on its own middle
        const one = by.get(name)!.clone(), box = new THREE.Box3().setFromObject(one), mid = box.getCenter(new THREE.Vector3()), holder = new THREE.Group()
        one.position.sub(new THREE.Vector3(mid.x, box.min.y, mid.z))
        holder.add(one); holder.scale.setScalar(size); holder.rotation.y = turn
        holder.position.set(x, y + (ground ? height(x, z) - 0.04 : 0), z)
        g.add(holder)
      }
      g.traverse(o => { if (o instanceof THREE.Mesh) { o.castShadow = true; o.receiveShadow = true } })
      return g
    }
  }, [models])
  const inside = useMemo(() => BUILDINGS.map(b => make([...SHARED(b), ...(b.kind === 'library' ? [...LIBRARY, ...BOOKS] : WORKSHOP)])), [make])
  const outside = useMemo(() => make(OUTSIDE, true), [make])
  return <>{BUILDINGS.map((b, i) => <House key={b.id} b={b} parts={inside[i]} title={nameOf(b, owners)} />)}
    <Board />
    <primitive object={outside} /></>
}
