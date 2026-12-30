import { useFrame, useLoader } from '@react-three/fiber'
import { useMemo, useRef } from 'react'
import * as THREE from 'three'
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js'
import { sign } from './Buildings'
import { ANCHORS, DOCK, EMPTY, height, HUT } from './map.ts'
import { url } from './Plants'
import { course, CRATES, type Course, type Ship } from './ships.ts'
import { time } from './time'

const P = 'pirate-kit/', FILES = [P + 'ship-large', P + 'boat-row-large', P + 'structure-platform-dock', P + 'structure-roof', P + 'crate', P + 'barrel'].map(url)
export const SIZE = { ship: 0.6, boat: 0.95, sunk: 0.55 }
const WOOD = '#a9683f', ROPE = '#d9bd8b'

function copy(o: THREE.Object3D) {
  const c = o.clone(); c.traverse(x => { if (x instanceof THREE.Mesh) { x.castShadow = true; x.receiveShadow = true } })
  return c
}
/** One ship or boat. It rocks a little with the water, and goes only where its course says. */
function Afloat({ model, size, low, at, still, phase, side = 0 }: { model: THREE.Object3D; size: number; low: number; at: () => Course; still: boolean; phase: number; side?: number }) {
  const body = useRef<THREE.Group>(null), mine = useMemo(() => copy(model), [model]), rock = useRef(phase), was = useRef<Course | null>(null)
  useFrame((_, step) => {
    if (!body.current) return
    if (!still) rock.current += Math.min(step, 0.1)
    const goal = at(), p = was.current ?? goal, near = Math.hypot(goal.x - p.x, goal.z - p.z), t = still || near > 30 || near < 0.02 ? 1 : Math.min(1, step * 1.2 + 0.02)
    const c = was.current = { x: p.x + (goal.x - p.x) * t, z: p.z + (goal.z - p.z) * t, face: goal.face }
    const r = still ? 0 : 1
    body.current.position.set(c.x + Math.cos(c.face) * side, low + r * Math.sin(rock.current * 0.9) * 0.035, c.z - Math.sin(c.face) * side)
    body.current.rotation.set(r * Math.sin(rock.current * 0.7) * 0.012, c.face, r * Math.sin(rock.current * 0.8 + 1) * 0.02, 'YXZ')
  })
  return <group ref={body} scale={size}><primitive object={mine} /></group>
}
const Coil = ({ x, y, z }: { x: number; y: number; z: number }) => <group position={[x, y, z]}>{[0, 1, 2].map(i => (
  <mesh key={i} position-y={0.05 + i * 0.085} rotation-x={-Math.PI / 2} castShadow><torusGeometry args={[0.26 - i * 0.03, 0.05, 6, 18]} /><meshStandardMaterial color={ROPE} roughness={1} /></mesh>))}</group>

export function Harbour({ ships, still, lit }: { ships: Ship[]; still: boolean; lit: string | null }) {
  const [ship, boat, dock, roof, crate, barrel] = useLoader(GLTFLoader, FILES).map(f => f.scene)
  const boards = useMemo(() => {
    const all = new THREE.Group(), n = 7, wide = (DOCK.from - DOCK.to) / n
    for (let i = 0; i < n; i++) { const d = copy(dock); d.scale.set(wide / 2.5, 0.8, (DOCK.half * 2) / 2.5); d.position.set(DOCK.from - wide * (i + 0.5), DOCK.up - 0.75, DOCK.z); all.add(d) }
    return all
  }, [dock])
  const hut = useMemo(() => copy(roof), [roof]), name = useMemo(() => sign('Harbour'), [])
  const things = useMemo(() => ([[barrel, -20.6, 3.2, 0.5], [barrel, -21.3, 3.05, 0.42], [crate, -24.6, 3.15, 0.62]] as const).map(([m, x, z, s], i) => { const c = copy(m); c.scale.setScalar(s); c.position.set(x, DOCK.up, z); c.rotation.y = i; return c }), [barrel, crate])
  const y = height(HUT.x, HUT.z), real = ships.filter(s => s.kind === 'import')
  return <>
    <primitive object={boards} />
    {things.map((t, i) => <primitive key={i} object={t} />)}
    <Coil x={-22.3} y={DOCK.up} z={3.1} /><Coil x={-26} y={DOCK.up} z={3.05} />
    {[-20, -24.8, -30.4, DOCK.to + 0.3].map(x => [DOCK.z - DOCK.half + 0.08, DOCK.z + DOCK.half - 0.08].map(z => <mesh key={x + ' ' + z} position={[x, 0, z]} castShadow><cylinderGeometry args={[0.1, 0.12, 3.4, 8]} /><meshStandardMaterial color={WOOD} roughness={1} /></mesh>))}
    <group position={[HUT.x, y, HUT.z]} rotation-y={HUT.turn}>
      <primitive object={hut} scale={0.95} />
      <mesh position={[0, 0.55, -0.7]} castShadow><boxGeometry args={[2.1, 1.1, 0.12]} /><meshStandardMaterial color="#d9a066" roughness={1} /></mesh>
      <mesh position={[0, 0.5, 0.75]} castShadow><boxGeometry args={[2.1, 0.12, 0.5]} /><meshStandardMaterial color="#c98d55" roughness={1} /></mesh>
      <group position={[0, 2.15, 1.42]}><mesh castShadow><boxGeometry args={[2.5, 0.56, 0.08]} /><meshStandardMaterial color={WOOD} roughness={1} /></mesh>
        <mesh position-z={0.046}><planeGeometry args={[2.36, 0.44]} /><meshStandardMaterial map={name} roughness={1} /></mesh></group>
      <Coil x={1.35} y={0} z={0.9} />
    </group>
    <Afloat model={ship} size={SIZE.ship} low={-SIZE.sunk} at={() => EMPTY.ship} still={still} phase={0} />
    <Afloat model={boat} size={0.7} low={-0.08} at={() => EMPTY.boat} still={still} phase={2} />
    {real.map(s => <Afloat key={s.id} model={ship} size={SIZE.ship} low={-SIZE.sunk} at={() => course(s, time.now(), still)} still={still} phase={4} />)}
    {real.filter(s => s.berth === 0).map(s => s.crates.map((c, i) => <Crate key={s.id + c.group} model={crate} at={i} ship={s} still={still} lit={lit === s.id} />))}
    {ships.filter(s => s.kind !== 'import').map(s => (s.kind === 'merge' ? [-1.12, 1.12] : [0]).map(side => <Afloat key={s.id + side} model={boat} size={s.kind === 'merge' ? 0.62 : SIZE.boat} low={-0.08} at={() => course(s, time.now(), still)} side={side} still={still} phase={side} />))}
  </>
}
/** One crate for each group of proposals. It is lifted from the ship to the dock, once the ship is here. */
function Crate({ model, at, ship, still, lit }: { model: THREE.Object3D; at: number; ship: Ship; still: boolean; lit: boolean }) {
  const body = useRef<THREE.Group>(null), mine = useMemo(() => copy(model), [model]), t = useRef(still ? 1 : 0), to = CRATES[at], from = ANCHORS[0]
  useFrame((_, step) => {
    if (!body.current) return
    const c = course(ship, time.now(), still), here = Math.hypot(c.x - from.x, c.z - from.z) < 0.4
    if (here) t.current = Math.min(1, t.current + step / 1.8)
    body.current.visible = here
    const e = t.current
    body.current.position.set(to.x, DOCK.up + 0.9 * (1 - e) + Math.sin(e * Math.PI) * 1.1, from.z + (to.z - from.z) * e)
  })
  return <group ref={body} visible={false} scale={0.72}><primitive object={mine} rotation-y={at * 0.3 - 0.2} />
    {lit && <mesh rotation-x={-Math.PI / 2} position-y={0.05}><ringGeometry args={[0.9, 1.08, 32]} /><meshBasicMaterial color="#fff" transparent opacity={0.9} depthWrite={false} toneMapped={false} /></mesh>}</group>
}
