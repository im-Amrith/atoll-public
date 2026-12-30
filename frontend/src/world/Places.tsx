import { useLoader } from '@react-three/fiber'
import { useEffect, useMemo } from 'react'
import * as THREE from 'three'
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js'
import { height, RESTS, TABLE, type Rest } from './map.ts'
import { url } from './Plants'
import { words } from './Stones'
import type { Table } from './story.ts'

const WOOD = '#a9683f', CLOTH = ['#ef8a5b', '#62b59a', '#f0b64a', '#5b9bc9']
const Post = ({ x, z, high }: { x: number; z: number; high: number }) => <mesh position={[x, high / 2 - 0.1, z]} castShadow><cylinderGeometry args={[0.08, 0.1, high + 0.2, 8]} /><meshStandardMaterial color={WOOD} roughness={1} /></mesh>

/** A cloth that hangs between two posts, lowest in the middle. */
function cloth() {
  const g = new THREE.PlaneGeometry(2.7, 1, 16, 4).rotateX(-Math.PI / 2), p = g.attributes.position
  for (let i = 0; i < p.count; i++) { const u = p.getX(i) / 1.35, v = p.getZ(i) * 2; p.setY(i, 0.42 + 0.62 * u * u + 0.12 * v * v * (1 - u * u)); p.setZ(i, p.getZ(i) * (1 - 0.8 * u * u)) }
  g.computeVertexNormals()
  return g
}
function Bed({ r, i, roof, hang }: { r: Rest; i: number; roof: THREE.Object3D; hang: THREE.BufferGeometry }) {
  const top = useMemo(() => { const o = roof.clone(); o.traverse(x => { if (x instanceof THREE.Mesh) { x.castShadow = true; x.receiveShadow = true } }); return o }, [roof])
  return <group position={[r.x, height(r.x, r.z), r.z]} rotation-y={r.face}>
    {r.kind === 'hut' ? <><primitive object={top} scale={0.86} /><mesh position-y={0.05} receiveShadow castShadow><boxGeometry args={[1.9, 0.12, 1.7]} /><meshStandardMaterial color={CLOTH[i % 4]} roughness={1} /></mesh></>
      : <>{[-1.45, 1.45].map(x => <Post key={x} x={x} z={0} high={1.35} />)}<mesh geometry={hang} castShadow receiveShadow><meshStandardMaterial color={CLOTH[i % 4]} roughness={1} side={THREE.DoubleSide} /></mesh></>}
  </group>
}

/** Both choices, side by side, on a board behind the round table. */
function choices(t: Table) {
  const c = document.createElement('canvas'); c.width = 900; c.height = 330
  const g = c.getContext('2d')!
  g.fillStyle = '#ef6f53'; g.fillRect(0, 0, 900, 330); g.fillStyle = '#fffaf0'; g.fillRect(14, 96, 422, 220); g.fillRect(464, 96, 422, 220)
  g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillStyle = '#fff'; g.fillText(words(g, `!  ${t.cards[0].subject}`, 800, 64, 40, 860), 450, 52)
  t.cards.forEach((card, i) => {
    g.fillStyle = '#0b3954'; g.fillText(words(g, card.value || card.text, 800, 84, 44, 390), 225 + i * 450, 184)
    g.fillStyle = '#47687c'; g.fillText(words(g, card.in_force ? '✓ agreed' : card.agent ?? card.owner, 600, 42, 28, 390), 225 + i * 450, 268)
  })
  const map = new THREE.CanvasTexture(c); map.colorSpace = THREE.SRGBColorSpace; map.anisotropy = 16
  return map
}
export const BEHIND = 1.9
function Board({ table }: { table: Table }) {
  const map = useMemo(() => choices(table), [table.cards.map(c => c.id + c.version).join()]) // eslint-disable-line
  useEffect(() => () => map.dispose(), [map])
  return <group position={[TABLE.x, height(TABLE.x, TABLE.z - BEHIND), TABLE.z - BEHIND]}>
    {[-1.7, 1.7].map(x => <Post key={x} x={x} z={-0.12} high={2.9} />)}
    <mesh position={[0, 2.35, -0.05]} castShadow><boxGeometry args={[4.2, 1.56, 0.1]} /><meshStandardMaterial color="#ef6f53" roughness={0.9} /></mesh>
    <mesh position={[0, 2.35, 0.01]}><planeGeometry args={[4.1, 1.5]} /><meshBasicMaterial map={map} toneMapped={false} /></mesh>
  </group>
}

export function Places({ table }: { table: Table | null }) {
  const roof = useLoader(GLTFLoader, url('pirate-kit/structure-roof')).scene, hang = useMemo(cloth, [])
  return <>{RESTS.map((r, i) => <Bed key={i} r={r} i={i} roof={roof} hang={hang} />)}{table && <Board table={table} />}
    {[-1.75, 1.75].map(x => <mesh key={x} position={[TABLE.x + x, height(TABLE.x + x, TABLE.z) + 0.02, TABLE.z]} receiveShadow><cylinderGeometry args={[0.72, 0.76, 0.12, 24]} /><meshStandardMaterial color="#f0b64a" roughness={1} /></mesh>)}</>
}
