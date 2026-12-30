import { useFrame, useLoader } from '@react-three/fiber'
import { useMemo, useRef } from 'react'
import * as THREE from 'three'
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js'
import { along, floor, height, route, slot, STONES, wayOut, type Point } from './map.ts'
import { url } from './Plants'
import type { Stone } from './story.ts'

const LOOK = { agreed: ['✓', '#2f9e5e'], waiting: ['?', '#d99a17'], disputed: ['!', '#dd5a3f'] } as const

function badge(look: Stone['look']) {
  const c = document.createElement('canvas'); c.width = c.height = 128
  const g = c.getContext('2d')!, [sign, colour] = LOOK[look]
  g.beginPath(); g.arc(64, 64, 58, 0, 7); g.fillStyle = '#fff'; g.fill(); g.beginPath(); g.arc(64, 64, 50, 0, 7); g.fillStyle = colour; g.fill()
  g.fillStyle = '#fff'; g.font = '700 78px "Segoe UI", system-ui, sans-serif'; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText(sign, 64, 68)
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace
  return t
}

/** A decision. Its colour and its sign say the same, so nobody needs to see the colour. */
export function StoneMark({ stone, lit, flash }: { stone: Stone; lit: boolean; flash: number | null }) {
  const file = useLoader(GLTFLoader, url('nature-kit/stone_tallH')), at = STONES[stone.at], y = height(at.x, at.z)
  const sign = useMemo(() => badge(stone.look), [stone.look]), glow = useRef<THREE.Mesh>(null), colour = LOOK[stone.look][1]
  const [rock, paint] = useMemo(() => {
    const paint = new THREE.MeshStandardMaterial({ color: '#dfe5e4', roughness: 0.95, flatShading: true, emissive: new THREE.Color(colour) }), rock = file.scene.clone()
    rock.traverse(o => { if (o instanceof THREE.Mesh) { o.material = paint; o.castShadow = o.receiveShadow = true } })
    return [rock, paint]
  }, [file, colour])
  useFrame(() => {
    const age = flash === null ? 99 : (Date.now() - flash) / 1000
    paint.emissiveIntensity = (lit ? 0.25 : 0.06) + (age > 0 && age < 6 ? 0.9 * Math.exp(-age * 0.6) : 0)
    if (glow.current) { const t = age / 1.6; glow.current.visible = t > 0 && t < 1; glow.current.scale.setScalar(0.5 + t * 3); (glow.current.material as THREE.MeshBasicMaterial).opacity = 0.8 * (1 - t) }
  })
  return (
    <group position={[at.x, y, at.z]} rotation-y={at.face}>
      <mesh position-y={0.07} receiveShadow castShadow><cylinderGeometry args={[0.72, 0.8, 0.16, 28]} /><meshStandardMaterial color="#f4ecd9" roughness={1} /></mesh>
      <mesh position-y={0.155} rotation-x={-Math.PI / 2}><ringGeometry args={[0.52, 0.68, 36]} /><meshBasicMaterial color={colour} toneMapped={false} /></mesh>
      <primitive object={rock} position={[0, 0.14, 0]} scale={1.75} />
      <sprite position={[0, 1.86, 0]} scale={lit ? 0.72 : 0.56}><spriteMaterial map={sign} toneMapped={false} /></sprite>
      <mesh ref={glow} position-y={0.2} rotation-x={-Math.PI / 2} visible={false}><ringGeometry args={[0.8, 1, 48]} /><meshBasicMaterial color="#ffe9a8" transparent depthWrite={false} blending={THREE.AdditiveBlending} toneMapped={false} /></mesh>
    </group>
  )
}

export const PACE = 7.5 // how fast the light runs, in steps of the island for each second
/** The way of the light: from the stone, over the paths, to where the AI is. */
export function lightWay(stone: Stone, to: string, now: Point): Point[] {
  const from = STONES[stone.at], start = 'ring' + stone.at, end = slot(to), all = [{ x: from.x, z: from.z }, ...along(route(start, end.node)), ...wayOut(end).reverse()]
  // somebody who is still walking is met on the way
  let best = all.length - 1, near = Math.hypot(end.x - now.x, end.z - now.z) < 0.3 ? 0 : Infinity
  if (near) all.forEach((p, i) => { const d = Math.hypot(p.x - now.x, p.z - now.z); if (d < near) { near = d; best = i } })
  return [...all.slice(0, best + 1), now]
}
export const long = (way: Point[]) => way.slice(1).reduce((n, p, i) => n + Math.hypot(p.x - way[i].x, p.z - way[i].z), 0)

let soft: THREE.CanvasTexture | null = null
function halo() {
  if (soft) return soft
  const c = document.createElement('canvas'); c.width = c.height = 128
  const g = c.getContext('2d')!, r = g.createRadialGradient(64, 64, 4, 64, 64, 64)
  r.addColorStop(0, 'rgba(255,214,110,1)'); r.addColorStop(0.4, 'rgba(255,170,50,0.45)'); r.addColorStop(1, 'rgba(255,150,30,0)')
  g.fillStyle = r; g.fillRect(0, 0, 128, 128)
  soft = new THREE.CanvasTexture(c); soft.colorSpace = THREE.SRGBColorSpace
  return soft
}

const vertex = `attribute float far; varying float f; varying vec2 u; void main() { f = far; u = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`
const fragment = `uniform float head; uniform float after; varying float f; varying vec2 u;
void main() { float d = head - f; if (d < 0.0) discard;
  float side = 1.0 - abs(u.x * 2.0 - 1.0); float front = exp(-d * 0.32); float trail = after * (0.55 + 0.45 * step(0.5, fract(f * 0.8)));
  float a = smoothstep(0.0, 0.7, side) * max(front, trail); gl_FragColor = vec4(mix(vec3(1.0, 0.56, 0.08), vec3(1.0, 0.93, 0.55), front * front), a); }`

/** The wave of light. It starts when the AI was really told. */
export function Light({ way, since, still }: { way: Point[]; since: number; still: boolean }) {
  const ball = useRef<THREE.Group>(null)
  const [shape, paint, track, sums] = useMemo(() => {
    const points: Point[] = []
    way.slice(1).forEach((p, i) => { const a = way[i], d = Math.hypot(p.x - a.x, p.z - a.z), n = Math.max(1, Math.round(d / 0.35)); for (let k = 0; k < n; k++) points.push({ x: a.x + ((p.x - a.x) * k) / n, z: a.z + ((p.z - a.z) * k) / n }) })
    points.push(way.at(-1)!)
    const sums: number[] = [], at: number[] = [], uv: number[] = [], far: number[] = [], index: number[] = []
    let sum = 0
    points.forEach((p, i) => {
      const a = points[Math.max(0, i - 1)], b = points[Math.min(points.length - 1, i + 1)], d = Math.hypot(b.x - a.x, b.z - a.z) || 1, nx = -(b.z - a.z) / d * 0.8, nz = (b.x - a.x) / d * 0.8
      if (i) sum += Math.hypot(p.x - points[i - 1].x, p.z - points[i - 1].z)
      sums.push(sum)
      for (const s of [-1, 1]) { const x = p.x + nx * s, z = p.z + nz * s; at.push(x, Math.max(floor(x, z), floor(p.x, p.z)) + 0.07, z); uv.push(s * 0.5 + 0.5, 0); far.push(sum) }
      if (i) { const k = i * 2; index.push(k - 2, k - 1, k, k - 1, k + 1, k) }
    })
    const g = new THREE.BufferGeometry()
    g.setAttribute('position', new THREE.Float32BufferAttribute(at, 3)); g.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2)); g.setAttribute('far', new THREE.Float32BufferAttribute(far, 1)); g.setIndex(index)
    return [g, new THREE.ShaderMaterial({ vertexShader: vertex, fragmentShader: fragment, transparent: true, depthWrite: false, side: THREE.DoubleSide, uniforms: { head: { value: 0 }, after: { value: 0.62 } } }), points, sums]
  }, [way])
  useFrame(() => {
    const head = still ? 999 : ((Date.now() - since) / 1000) * PACE, i = sums.findIndex(s => s > head)
    paint.uniforms.head.value = head
    if (!ball.current) return
    ball.current.visible = i > 0
    if (i > 0) { const p = track[i]; ball.current.position.set(p.x, floor(p.x, p.z) + 0.55, p.z) }
  })
  return <><mesh geometry={shape} material={paint} renderOrder={1} />
    <group ref={ball} visible={false}><mesh><sphereGeometry args={[0.3, 20, 14]} /><meshBasicMaterial color="#fffbe6" toneMapped={false} /></mesh>
      <sprite scale={3.2}><spriteMaterial map={halo()} transparent depthWrite={false} blending={THREE.AdditiveBlending} toneMapped={false} /></sprite></group></>
}
