import { useMemo } from 'react'
import { sign } from './Buildings'
import { height, POST } from './map.ts'

const STRIPES = ['#f0b64a', '#fffaf0', '#f0b64a', '#fffaf0', '#f0b64a']
/** Where AIs write to each other. A letter lies on the counter only for the person whose letter it is. */
export function PostOffice({ letters }: { letters: number }) {
  const name = useMemo(() => sign('Post office'), [])
  return <group position={[POST.x, height(POST.x, POST.z), POST.z]} scale={0.78}>
    <mesh position={[0, 0.5, 0]} castShadow receiveShadow><boxGeometry args={[3, 1, 0.8]} /><meshStandardMaterial color="#d9a066" roughness={1} /></mesh>
    <mesh position={[0, 1.03, 0.06]} castShadow receiveShadow><boxGeometry args={[3.2, 0.1, 1.05]} /><meshStandardMaterial color="#a9683f" roughness={1} /></mesh>
    <mesh position={[0, 1.25, -0.75]} castShadow receiveShadow><boxGeometry args={[3, 2.5, 0.12]} /><meshStandardMaterial color="#ece4d2" roughness={1} /></mesh>
    {[0, 1, 2, 3].map(i => [0, 1].map(k => <mesh key={`${i} ${k}`} position={[-1.05 + i * 0.7, 1.42 + k * 0.42, -0.68]}><boxGeometry args={[0.58, 0.32, 0.04]} /><meshStandardMaterial color="#a9683f" roughness={1} /></mesh>))}
    {[-1.45, 1.45].map(x => <mesh key={x} position={[x, 1.2, 0.5]} castShadow><cylinderGeometry args={[0.06, 0.07, 2.4, 8]} /><meshStandardMaterial color="#a9683f" roughness={1} /></mesh>)}
    <group position={[0, 2.5, -0.05]} rotation-x={0.2}>{STRIPES.map((c, i) => <mesh key={i} position-x={-1.36 + i * 0.68} castShadow><boxGeometry args={[0.68, 0.1, 1.9]} /><meshStandardMaterial color={c} roughness={1} /></mesh>)}</group>
    <group position={[0, 2.86, 0.62]}><mesh castShadow><boxGeometry args={[2.7, 0.58, 0.08]} /><meshStandardMaterial color="#a9683f" roughness={1} /></mesh>
      <mesh position-z={0.046}><planeGeometry args={[2.56, 0.46]} /><meshStandardMaterial map={name} roughness={1} /></mesh></group>
    {Array.from({ length: Math.min(letters, 4) }, (_, i) => <group key={i} position={[-0.9 + i * 0.6, 1.14 + i * 0.002, 0.25]} rotation-y={0.25 - i * 0.2}>
      <mesh castShadow><boxGeometry args={[0.46, 0.05, 0.32]} /><meshStandardMaterial color="#ffffff" roughness={0.8} /></mesh>
      <mesh position-y={0.03}><boxGeometry args={[0.12, 0.02, 0.12]} /><meshStandardMaterial color="#d4553b" roughness={0.8} /></mesh></group>)}
  </group>
}
