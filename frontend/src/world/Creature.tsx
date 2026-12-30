import { useMemo } from 'react'
import * as THREE from 'three'

export const BODIES = ['crab', 'otter', 'puffin', 'gecko', 'turtle', 'octopus'] as const
export type Body = typeof BODIES[number]
export const COLOURS = ['#ef7d63', '#a9774f', '#4a5f86', '#7fb85a', '#3f9d8d', '#a98ad6', '#f0b54a', '#e58fb0'] as const

const ball = new THREE.SphereGeometry(1, 28, 20), cone = new THREE.ConeGeometry(1, 1, 18), stick = new THREE.CapsuleGeometry(0.5, 1, 6, 14)
type V = [number, number, number]

function Part({ at, size, paint, turn = [0, 0, 0], shape = ball }: { at: V; size: V | number; paint: THREE.Material; turn?: V; shape?: THREE.BufferGeometry }) {
  return <mesh geometry={shape} material={paint} position={at} scale={size} rotation={turn} castShadow receiveShadow />
}
const eyeWhite = new THREE.MeshStandardMaterial({ color: '#ffffff', roughness: 0.35 }), black = new THREE.MeshStandardMaterial({ color: '#17303f', roughness: 0.25 })
const band = new THREE.MeshStandardMaterial({ color: '#c8452f', roughness: 0.6 }), beak = new THREE.MeshStandardMaterial({ color: '#f39a3d', roughness: 0.6 }), glint = new THREE.MeshBasicMaterial({ color: '#ffffff' })

function Eyes({ y, z, apart, size = 0.115, shut = false }: { y: number; z: number; apart: number; size?: number; shut?: boolean }) {
  return <>{[-1, 1].map(s => shut
    ? <Part key={s} at={[s * apart, y - 0.02, z + size * 0.7]} size={[size * 0.85, 0.018, 0.03]} paint={black} />
    : <group key={s} position={[s * apart, y, z]}><Part at={[0, 0, 0]} size={size} paint={eyeWhite} /><Part at={[-s * size * 0.12, 0, size * 0.55]} size={size * 0.62} paint={black} />
      <Part at={[size * 0.18, size * 0.28, size * 1.05]} size={size * 0.17} paint={glint} /></group>)}</>
}

/** Rounded little animals, drawn here and nowhere else. About one unit tall, looking towards +z. */
export function Creature({ body, colour, asleep = false, hand = false }: { body: Body; colour: string; asleep?: boolean; hand?: boolean }) {
  const [skin, pale, dark] = useMemo(() => {
    const c = new THREE.Color(colour), make = (x: THREE.Color) => new THREE.MeshStandardMaterial({ color: x, roughness: 0.75 })
    return [make(c), make(c.clone().lerp(new THREE.Color('#fff7e6'), 0.68)), make(c.clone().multiplyScalar(0.68))]
  }, [colour])
  const feet = (x: number, paint: THREE.Material, z = 0.14) => [-1, 1].map(s => <Part key={'f' + s} at={[s * x, 0.07, z]} size={[0.15, 0.08, 0.2]} paint={paint} />)
  const arm = (x: number, y: number, paint: THREE.Material) => [-1, 1].map(s => hand && s > 0
    ? <Part key={'a' + s} at={[x * 1.05, y + 0.36, 0.05]} size={[0.15, 0.27, 0.15]} turn={[0, 0, -0.35]} paint={paint} shape={stick} />
    : <Part key={'a' + s} at={[s * x, y, 0.13]} size={[0.14, 0.22, 0.14]} turn={[-0.5, 0, s * 0.45]} paint={paint} shape={stick} />)
  switch (body) {
    case 'crab': return <group>
      <Part at={[0, 0.42, 0]} size={[0.58, 0.36, 0.44]} paint={skin} /><Part at={[0, 0.32, 0.12]} size={[0.44, 0.23, 0.34]} paint={pale} />
      {[-1, 1].map(s => <group key={s}>
        <Part at={[s * 0.2, 0.82, 0.12]} size={[0.07, 0.16, 0.07]} paint={skin} shape={stick} />
        {[0, 1, 2].map(n => <Part key={n} at={[s * (0.42 + n * 0.06), 0.14, 0.2 - n * 0.2]} size={[0.09, 0.2, 0.09]} turn={[0, 0, s * 0.7]} paint={dark} shape={stick} />)}
        <group position={[s * 0.7, hand && s > 0 ? 0.95 : 0.46, 0.22]} rotation={[0, 0, s * -0.25]}><Part at={[0, 0, 0]} size={[0.2, 0.17, 0.15]} paint={skin} />
          <Part at={[s * -0.05, 0.17, 0.02]} size={[0.07, 0.13, 0.08]} turn={[0, 0, 0.35]} paint={skin} /><Part at={[s * 0.11, 0.15, 0.02]} size={[0.06, 0.11, 0.08]} turn={[0, 0, -0.35]} paint={skin} /></group></group>)}
      <Eyes y={1.0} z={0.12} apart={0.2} size={0.13} shut={asleep} /></group>
    case 'otter': return <group>
      <Part at={[0, 0.5, 0]} size={[0.38, 0.5, 0.34]} paint={skin} /><Part at={[0, 0.42, 0.12]} size={[0.27, 0.36, 0.26]} paint={pale} />
      <Part at={[0, 1.0, 0.03]} size={[0.36, 0.31, 0.32]} paint={skin} /><Part at={[0, 0.89, 0.23]} size={[0.27, 0.15, 0.16]} paint={pale} /><Part at={[0, 0.97, 0.38]} size={[0.065, 0.045, 0.045]} paint={black} />
      {[-1, 1].map(s => <Part key={s} at={[s * 0.33, 1.12, -0.02]} size={[0.07, 0.075, 0.05]} paint={dark} />)}
      <Part at={[0.34, 0.16, -0.32]} size={[0.13, 0.42, 0.13]} turn={[0.9, 0, -0.9]} paint={dark} shape={stick} />
      {arm(0.37, 0.56, skin)}{feet(0.2, dark)}<Eyes y={1.05} z={0.27} apart={0.15} size={0.075} shut={asleep} /></group>
    case 'puffin': return <group>
      <Part at={[0, 0.55, 0]} size={[0.42, 0.55, 0.38]} paint={skin} /><Part at={[0, 0.48, 0.13]} size={[0.32, 0.43, 0.3]} paint={eyeWhite} />
      {[-1, 1].map(s => <group key={s}><Part at={[s * 0.15, 0.92, 0.2]} size={[0.16, 0.17, 0.12]} paint={eyeWhite} />
        <Part at={[s * 0.42, hand && s > 0 ? 0.88 : 0.55, 0]} size={[0.09, 0.32, 0.2]} turn={[0, 0, hand && s > 0 ? -2.4 : s * 0.25]} paint={dark} /></group>)}
      <Part at={[0, 0.85, 0.44]} size={[0.13, 0.36, 0.23]} turn={[Math.PI / 2, 0, 0]} paint={beak} shape={cone} /><Part at={[0, 0.85, 0.34]} size={[0.125, 0.23, 0.05]} paint={band} />{feet(0.17, beak, 0.2)}
      <Eyes y={0.96} z={0.27} apart={0.16} size={0.07} shut={asleep} /></group>
    case 'gecko': return <group>
      <Part at={[0, 0.42, 0]} size={[0.33, 0.42, 0.32]} paint={skin} /><Part at={[0, 0.38, 0.1]} size={[0.24, 0.32, 0.25]} paint={pale} />
      <Part at={[0, 0.92, 0.08]} size={[0.43, 0.29, 0.36]} paint={skin} /><Part at={[0, 0.83, 0.15]} size={[0.36, 0.17, 0.31]} paint={pale} />
      {[[-0.34, 0.12, -0.25, 0.13], [-0.55, 0.15, -0.22, 0.11], [-0.71, 0.27, -0.16, 0.085], [-0.7, 0.42, -0.12, 0.065], [-0.58, 0.47, -0.1, 0.05]].map(([x, y, z, r], n) => <Part key={n} at={[x, y, z]} size={r * 1.25} paint={n % 2 ? dark : skin} />)}
      {[0, 1, 2].map(n => <Part key={'s' + n} at={[(n - 1) * 0.14, 1.17 - Math.abs(n - 1) * 0.03, 0]} size={0.055} paint={dark} />)}
      {arm(0.32, 0.45, skin)}{feet(0.2, dark)}<Eyes y={1.06} z={0.26} apart={0.25} size={0.125} shut={asleep} /></group>
    case 'turtle': return <group>
      <Part at={[0, 0.48, -0.12]} size={[0.5, 0.47, 0.4]} paint={dark} /><Part at={[0, 0.45, 0.06]} size={[0.38, 0.4, 0.32]} paint={pale} />
      {[[-0.3, 0.72, -0.26], [0.3, 0.72, -0.26], [0, 0.88, -0.24], [-0.4, 0.42, -0.2], [0.4, 0.42, -0.2]].map((p, n) => <Part key={n} at={p as V} size={[0.13, 0.13, 0.08]} paint={skin} />)}
      <Part at={[0, 1.0, 0.16]} size={[0.31, 0.28, 0.29]} paint={skin} />{arm(0.46, 0.48, skin)}{feet(0.24, skin)}
      <Eyes y={1.05} z={0.37} apart={0.14} size={0.085} shut={asleep} /></group>
    case 'octopus': return <group>
      <Part at={[0, 0.74, -0.02]} size={[0.44, 0.48, 0.41]} paint={skin} /><Part at={[0, 0.36, 0]} size={[0.36, 0.2, 0.34]} paint={skin} />
      {[0, 1, 2, 3, 4, 5, 6].map(n => { const a = n / 7 * Math.PI * 2 + 0.22
        return hand && n === 0 ? <Part key={n} at={[0.52, 0.86, 0.05]} size={[0.15, 0.32, 0.15]} turn={[0, 0, -0.6]} paint={skin} shape={stick} />
          : <group key={n}><Part at={[Math.cos(a) * 0.36, 0.2, Math.sin(a) * 0.34]} size={[0.16, 0.2, 0.16]} paint={skin} /><Part at={[Math.cos(a) * 0.52, 0.09, Math.sin(a) * 0.5]} size={[0.14, 0.1, 0.14]} paint={pale} /></group> })}
      {[[-0.22, 1.1, 0.14], [0.02, 1.2, 0.02], [0.26, 1.02, 0.16]].map((p, n) => <Part key={'d' + n} at={p as V} size={[0.07, 0.05, 0.07]} paint={pale} />)}
      <Eyes y={0.76} z={0.32} apart={0.17} size={0.115} shut={asleep} /></group>
  }
}
