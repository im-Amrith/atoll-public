import { useMemo } from 'react'
import * as THREE from 'three'
import { at, GATE, groundAt } from './ground'

const m = (color: string, roughness = 0.85) => new THREE.MeshStandardMaterial({ color, roughness, flatShading: true })
const wood = m('#b98654'), light = m('#dcb27c'), trunk = m('#a67c52'), leaf = new THREE.MeshStandardMaterial({ color: '#4f9e57', roughness: 0.8, side: THREE.DoubleSide, flatShading: true })
const leafy = new THREE.MeshStandardMaterial({ color: '#69b562', roughness: 0.8, side: THREE.DoubleSide, flatShading: true }), nut = m('#7a5636'), rock = m('#b9b3a5'), bush = m('#6eae5c'), bush2 = m('#84bf67')
const roof = m('#e8c987'), cream = m('#fff6df'), screen = new THREE.MeshStandardMaterial({ color: '#dff7f3', emissive: '#9fe8dc', emissiveIntensity: 0.35, roughness: 0.4 }), grey = m('#5b7280', 0.6)
const books = ['#b23a2e', '#0b5d7a', '#e0a52f', '#3b8a5a', '#8a6bb8', '#d9826b'].map(c => m(c))
const box = new THREE.BoxGeometry(1, 1, 1), tube = new THREE.CylinderGeometry(1, 1, 1, 20), post = new THREE.CylinderGeometry(1, 1, 1, 8), stone = new THREE.DodecahedronGeometry(1, 0), blob = new THREE.IcosahedronGeometry(1, 1)
type V = [number, number, number]
const Solid = ({ shape = box, paint, at: p, size, turn = [0, 0, 0] }: { shape?: THREE.BufferGeometry; paint: THREE.Material; at: V; size: V | number; turn?: V }) =>
  <mesh geometry={shape} material={paint} position={p} scale={size} rotation={turn} castShadow receiveShadow />

/** Puts something on the ground, turned towards a point or by an angle. */
export function On({ x, z, turn = 0, size = 1, children }: { x: number; z: number; turn?: number; size?: number; children: React.ReactNode }) {
  return <group position={[x, groundAt(x, z), z]} rotation-y={turn} scale={size}>{children}</group>
}

function leafShape() {
  const along = 7, place: number[] = [], p = (i: number, side: number): V => {
    const k = i / along, wide = Math.sin(Math.min(1, k * 1.15 + 0.06) * Math.PI) * 0.21 + 0.015
    return [side * wide, 0.42 * Math.sin(k * 2.2) - k * k * 0.95 - Math.abs(side) * wide * 0.55, k * 1.55]
  }
  for (let i = 0; i < along; i++) for (const s of [-1, 1]) {
    const a = p(i, 0), b = p(i + 1, 0), c = p(i, s), d = p(i + 1, s)
    place.push(...a, ...c, ...b, ...b, ...c, ...d)
  }
  const g = new THREE.BufferGeometry()
  g.setAttribute('position', new THREE.Float32BufferAttribute(place, 3)); g.computeVertexNormals()
  return g
}
const oneLeaf = leafShape()

function Palm({ x, z, tall = 2.6, lean = 0.5, turn = 0 }: { x: number; z: number; tall?: number; lean?: number; turn?: number }) {
  const [shape, top] = useMemo(() => {
    const line = new THREE.QuadraticBezierCurve3(new THREE.Vector3(0, -0.1, 0), new THREE.Vector3(lean * 0.15, tall * 0.55, 0), new THREE.Vector3(lean, tall, 0))
    return [new THREE.TubeGeometry(line, 9, 0.1, 7), line.getPoint(1)]
  }, [tall, lean])
  return <On x={x} z={z} turn={turn}><mesh geometry={shape} material={trunk} castShadow receiveShadow />
    <group position={top}>{Array.from({ length: 9 }, (_, n) => <mesh key={n} geometry={oneLeaf} material={n % 2 ? leaf : leafy} rotation-y={n / 9 * Math.PI * 2 + 0.3} scale={n % 2 ? 0.95 : 0.8} castShadow />)}
      {[0, 1, 2].map(n => <Solid key={n} shape={blob} paint={nut} at={[Math.cos(n * 2.1) * 0.14, -0.08, Math.sin(n * 2.1) * 0.14]} size={0.1} />)}</group></On>
}

export function Desk() {
  return <group><Solid paint={light} at={[0, 0.52, 0]} size={[1.0, 0.08, 0.62]} />
    {[[-0.43, 0.24], [0.43, 0.24], [-0.43, -0.24], [0.43, -0.24]].map(([a, b], n) => <Solid key={n} paint={wood} at={[a, 0.24, b]} size={[0.07, 0.5, 0.07]} />)}
    <Solid paint={grey} at={[-0.08, 0.575, 0.06]} size={[0.46, 0.03, 0.3]} /><Solid paint={grey} at={[-0.08, 0.76, -0.12]} size={[0.5, 0.36, 0.03]} turn={[-0.18, 0, 0]} />
    <Solid paint={screen} at={[-0.08, 0.765, -0.1]} size={[0.44, 0.3, 0.02]} turn={[-0.18, 0, 0]} /><Solid shape={tube} paint={books[5]} at={[0.36, 0.62, 0.12]} size={[0.06, 0.12, 0.06]} /></group>
}

/** Open on all sides: a roof on four posts, and shelves of books. */
function Library() {
  const roofShape = useMemo(() => new THREE.ConeGeometry(1, 1, 4, 1).rotateY(Math.PI / 4), [])
  return <group><Solid paint={cream} at={[0, 0.05, 0]} size={[3.3, 0.16, 2.0]} /><Solid paint={cream} at={[0, -0.02, 1.15]} size={[1.3, 0.12, 0.4]} />
    {[[-1.45, 0.8], [1.45, 0.8], [-1.45, -0.8], [1.45, -0.8]].map(([a, b], n) => <Solid key={n} shape={post} paint={wood} at={[a, 1.05, b]} size={[0.08, 1.95, 0.08]} />)}
    <mesh geometry={roofShape} material={roof} position={[0, 2.45, 0]} scale={[2.75, 0.95, 1.95]} castShadow receiveShadow />
    <Solid paint={wood} at={[0, 1.0, -0.72]} size={[2.6, 1.7, 0.08]} />
    {[0.22, 0.78, 1.34].map(y => <group key={y}><Solid paint={light} at={[0, y, -0.52]} size={[2.6, 0.06, 0.4]} />
      {Array.from({ length: 17 }, (_, n) => (n * 7 + Math.round(y * 10)) % 6 === 0 ? null : <Solid key={n} paint={books[(n * 5 + Math.round(y * 9)) % 6]} at={[-1.18 + n * 0.146, y + 0.2 + (n % 3) * 0.02, -0.5]} size={[0.1, 0.33 + (n % 3) * 0.05, 0.27]} />)}</group>)}
    <Solid paint={light} at={[0.75, 0.42, 0.2]} size={[0.7, 0.07, 0.45]} /><Solid paint={wood} at={[0.75, 0.25, 0.2]} size={[0.1, 0.32, 0.1]} /><Solid paint={cream} at={[0.75, 0.49, 0.2]} size={[0.42, 0.04, 0.28]} turn={[0, 0.2, 0]} /></group>
}

function RoundTable() {
  return <group><Solid shape={tube} paint={cream} at={[0, 0.02, 0]} size={[1.75, 0.08, 1.75]} /><Solid shape={tube} paint={light} at={[0, 0.58, 0]} size={[0.78, 0.09, 0.78]} /><Solid shape={tube} paint={wood} at={[0, 0.3, 0]} size={[0.13, 0.5, 0.13]} />
    {[35, 145, 215, 325].map(d => { const [a, b] = at(d, 1.22); return <Solid key={d} shape={tube} paint={wood} at={[a, 0.2, b]} size={[0.24, 0.32, 0.24]} /> })}</group>
}

/** Two posts and a beam over the opening of the ring. Empty until chats can be moved. */
function Gate() {
  return <group>{[-1.25, 1.25].map(x => <group key={x}><Solid shape={post} paint={wood} at={[x, 0.9, 0]} size={[0.13, 2.9, 0.13]} /><Solid shape={stone} paint={rock} at={[x, -0.1, 0.1]} size={[0.42, 0.3, 0.42]} /></group>)}
    <Solid paint={light} at={[0, 2.3, 0]} size={[3.3, 0.2, 0.24]} /><Solid paint={wood} at={[0, 1.95, 0]} size={[2.7, 0.12, 0.14]} /></group>
}

export const LIBRARY = at(268, 8.9), TABLE = at(104, 8.6)

export function Places() {
  const plants: [number, number, number][] = [[128, 7.3, 0.3], [137, 10.2, 0.36], [160, 10.4, 0.42], [190, 10.5, 0.4], [214, 10.4, 0.45], [246, 10.3, 0.45], [292, 10.4, 0.5], [318, 10.2, 0.42], [340, 7.2, 0.28], [24, 7.6, 0.3], [66, 8.6, 0.32], [82, 7.3, 0.24], [300, 7.1, 0.28], [226, 7.0, 0.3]]
  const stones: [number, number, number][] = [[121, 10.9, 0.3], [56, 9.6, 0.34], [33, 9.4, 0.26], [176, 11.4, 0.3], [31, 7.9, 0.28], [2, 10.8, 0.3], [333, 11.1, 0.32], [148, 6.4, 0.24], [57, 7.7, 0.24], [255, 6.3, 0.22]]
  const [gx, gz] = at(GATE)
  return <>
    <On x={LIBRARY[0]} z={LIBRARY[1]} size={1.12}><Library /></On>
    <On x={TABLE[0]} z={TABLE[1]}><RoundTable /></On>
    <group position={[gx, 0, gz]} rotation-y={-(GATE + 90) * Math.PI / 180}><Gate /></group>
    {([[158, 10.7, 2.7, 0.7, 3.2], [201, 10.2, 3.1, 0.7, 3], [206, 9.7, 2.3, -0.6, 2], [240, 9.8, 2.9, 0.5, 1], [297, 9.9, 3.2, 0.7, 0.3], [303, 9.3, 2.4, -0.5, 0.9], [345, 9.7, 2.8, 0.7, 0.4], [21, 9.9, 2.6, 0.8, 5.8], [62, 10.2, 1.9, 0.6, 5.0]] as const).map(([d, r, tall, lean, turn], n) => {
      const [x, z] = at(d, r); return <Palm key={n} x={x} z={z} tall={tall} lean={lean} turn={turn} /> })}
    {plants.map(([d, r, s], n) => { const [x, z] = at(d, r); return <On key={n} x={x} z={z}><Solid shape={blob} paint={n % 2 ? bush : bush2} at={[0, s * 0.45, 0]} size={[s * 1.15, s * 0.85, s]} /><Solid shape={blob} paint={n % 2 ? bush2 : bush} at={[s * 0.85, s * 0.25, s * 0.3]} size={s * 0.6} /></On> })}
    {stones.map(([d, r, s], n) => { const [x, z] = at(d, r); return <Solid key={n} shape={stone} paint={rock} at={[x, groundAt(x, z) + s * 0.25, z]} size={[s * 1.2, s * 0.8, s]} turn={[n, n * 2, 0]} /> })}
  </>
}

const face = new THREE.MeshStandardMaterial({ color: '#fdf8ea', roughness: 0.9, emissive: '#fdf8ea', emissiveIntensity: 0.32 }), wet = m('#c8c2ae'), line = new THREE.MeshBasicMaterial({ color: '#7c251c' })
const EDGE = { agreed: '#2f8f5b', waiting: '#f7c23c', disputed: '#d6523f' }
const edges = Object.fromEntries(Object.entries(EDGE).map(([k, c]) => [k, new THREE.MeshStandardMaterial({ color: c, roughness: 0.55, emissive: c, emissiveIntensity: 0.12 })])) as unknown as Record<keyof typeof EDGE, THREE.Material>
export type StoneState = keyof typeof EDGE

/** A decision: a stone that stands in the lagoon, with a coloured edge. A disputed one is cracked. */
export function Stone({ state, turn = 0 }: { state: StoneState; turn?: number }) {
  return <group rotation-y={turn}><Solid shape={tube} paint={wet} at={[0, -0.02, 0]} size={[0.72, 0.2, 0.62]} />
    <Solid paint={face} at={[0, 0.78, 0]} size={[0.98, 1.42, 0.42]} /><Solid paint={edges[state]} at={[0, 1.54, 0]} size={[1.08, 0.14, 0.52]} />
    {[-0.52, 0.52].map(x => <Solid key={x} paint={edges[state]} at={[x, 0.82, 0]} size={[0.07, 1.36, 0.46]} />)}
    {state === 'disputed' && [[-0.36, 1.36, 0.45], [-0.3, 1.12, -0.4], [-0.38, 0.88, 0.4], [0.33, 0.4, 0.5], [0.39, 0.2, -0.45]].map(([x, y, a], n) => <mesh key={n} geometry={box} material={line} position={[x, y, 0.215]} rotation-z={a} scale={[0.03, 0.27, 0.012]} />)}</group>
}
