import { useFrame, useLoader } from '@react-three/fiber'
import { useEffect, useMemo, useRef, type RefObject } from 'react'
import * as THREE from 'three'
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js'
import { clone } from 'three/examples/jsm/utils/SkeletonUtils.js'
import type { Crowd } from './crowd.ts'
import { floor, slot } from './map.ts'
import { url } from './Plants'
import type { Being } from './story.ts'

/** Which animation belongs to which pose. The animals have none for typing or reading, so those two use the closest one. */
const PET: Record<Being['pose'], string> = { work: 'idle', read: 'head-tilt', free: 'look-around', sleep: 'sleep', needs: 'wave', told: 'look-around', settle: 'positive', aboard: 'idle', debate: 'head-tilt', leave: 'idle', talk: 'positive' }
const PERSON: Record<Being['pose'], string> = { work: 'idle', read: 'idle', free: 'idle', sleep: 'sit', needs: 'idle', told: 'idle', settle: 'interact-right', aboard: 'idle', debate: 'idle', leave: 'idle', talk: 'idle' }
export const TONES = { told: '#f2a93b', seen: '#f2a93b', confirmed: '#3fae6a', needs: '#ef6f53', chosen: '#ffffff' }

export function Character({ being, crowd, still, lit, reached }: { being: Being; crowd: RefObject<Crowd>; still: boolean; lit: boolean; reached: boolean }) {
  const file = useLoader(GLTFLoader, url(being.model)), pet = being.kind === 'ai'
  const body = useRef<THREE.Group>(null), ring = useRef<THREE.Mesh>(null)
  const [model, mixer, paints] = useMemo(() => {
    const model = clone(file.scene), paints: THREE.MeshStandardMaterial[] = []
    model.traverse(o => { if (o instanceof THREE.Mesh) { o.castShadow = true; o.receiveShadow = false; o.frustumCulled = false; o.material = o.material.clone(); if (being.standsFor) { o.material.transparent = true; o.material.opacity = 0.5; o.castShadow = false } paints.push(o.material) } })
    return [model, new THREE.AnimationMixer(model), paints]
  }, [file, being.standsFor])
  const paws = useMemo(() => ['leg-front-left', 'leg-front-right', 'wing-left', 'wing-right', 'arm-left', 'arm-right'].map(n => model.getObjectByName(n)).filter(o => !!o).map((o, i) => ({ o, i, rest: o.rotation.x })), [model])
  const typing = useRef(0), beat = useRef(0)
  const current = useRef<THREE.AnimationAction | null>(null)
  useEffect(() => () => { mixer.stopAllAction(); paints.forEach(p => p.dispose()) }, [mixer, paints])
  useEffect(() => { for (const p of paints) { p.emissive.set('#ffffff'); p.emissiveIntensity = lit ? 0.16 : 0 } }, [lit, paints])

  function play(name: string) {
    const clip = file.animations.find(a => a.name === name)
    if (!clip || current.current?.getClip() === clip) return
    const next = mixer.clipAction(clip)
    next.reset().play()
    if (current.current && !still) next.crossFadeFrom(current.current, 0.25, false)
    else current.current?.stop()
    current.current = next
  }
  useFrame((_, step) => {
    const w = crowd.current.all.get(being.id)
    if (!w || !body.current) return
    const s = slot(w.to), there = !w.moving
    play(w.moving && !w.halted ? 'walk' : being.pose === 'told' && reached ? pet ? 'look-around' : 'idle' : there ? (pet ? PET : PERSON)[being.pose] : 'idle')
    if (!still) mixer.update(Math.min(step, 0.1) * (w.moving ? 1.25 : 0.8))
    else mixer.setTime(0.4)
    // it types only at the desk, and only while there are fresh signs of real work
    const types = being.pose === 'work' && !!being.busy && there && !still
    typing.current += ((types ? 1 : 0) - typing.current) * Math.min(1, step * 5); beat.current += step
    if (typing.current > 0.01) for (const p of paws) p.o.rotation.x = p.rest - typing.current * (0.55 + 0.35 * Math.max(0, Math.sin(beat.current * 11 + p.i * Math.PI + being.id.charCodeAt(0))))
    else for (const p of paws) if (!current.current?.getClip().tracks.some(t => t.name.startsWith(p.o.name + '.'))) p.o.rotation.x = p.rest
    const up = floor(w.x, w.z) + (there ? s.up : 0), y = body.current.position.y
    body.current.position.set(w.x, Math.abs(up - y) > 2 || still ? up : y + (up - y) * Math.min(1, step * 12), w.z)
    body.current.rotation.y = w.face
  })
  const tone = being.pose === 'needs' ? TONES.needs : being.change && (being.change.status === 'confirmed' ? TONES.confirmed : being.change.status === 'told' && reached || being.change.status === 'seen' ? TONES.told : '')
  return (
    <group ref={body} position={[0, -9, 0]}>
      <primitive object={model} scale={pet ? 0.92 : 2.1} />
      {(tone || lit) && <mesh ref={ring} rotation-x={-Math.PI / 2} position-y={0.045} renderOrder={2}><ringGeometry args={[0.74, 0.9, 40]} /><meshBasicMaterial color={tone || TONES.chosen} transparent opacity={0.95} depthWrite={false} toneMapped={false} /></mesh>}
    </group>
  )
}
