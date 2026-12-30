import { Canvas, useFrame, useThree } from '@react-three/fiber'
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import * as THREE from 'three'
import { Creature, type Body } from './Creature'
import { at, groundAt, landGeometry } from './ground'
import { Desk, On, Places, Stone, type StoneState } from './Places'
import { Water } from './Water'

export type Being = { id: string; name: string; owner: string; body: Body; colour: string; task: string; icon: string; word: string; tone?: 'good' | 'look' | 'against'; asleep?: boolean; hand?: boolean; desk: number }
export type Block = { id: string; subject: string; value: string; state: StoneState }
export type World = { beings: Being[]; blocks: Block[] }

/** Words are ordinary page text that follows a point in the scene, so they stay sharp and can be read aloud. */
type Pin = { point: THREE.Vector3; node: HTMLElement | null }
function Follow({ pins }: { pins: Map<string, Pin> }) {
  const { camera, size } = useThree(), v = useMemo(() => new THREE.Vector3(), [])
  useFrame(() => {
    for (const { point, node } of pins.values()) if (node) {
      v.copy(point).project(camera)
      node.style.transform = `translate(${((v.x + 1) / 2 * size.width).toFixed(1)}px, ${((1 - v.y) / 2 * size.height).toFixed(1)}px) translate(-50%, ${node.classList.contains('under') ? '0' : '-100%'})`
    }
  })
  return null
}

function View() {
  const { camera, size, invalidate } = useThree()
  useEffect(() => {
    const c = camera as THREE.PerspectiveCamera, wide = size.width / size.height
    const tall = wide < 1.1 // a phone looks down a little more, so that the ring fills the picture
    const back = Math.max(1, (tall ? 0.95 : 1.36) / wide) // step back until the whole ring fits
    c.position.set(0, (tall ? 14.5 : 11.4) * back, (tall ? 24 : 25.2) * back); c.fov = tall ? 52 : 42; c.near = 1; c.far = 1200
    c.lookAt(0, (tall ? 4.2 : 3.4) * back, 0); c.updateProjectionMatrix(); c.updateMatrixWorld(); invalidate()
  }, [camera, size, invalidate])
  return null
}

function Sky() {
  const { scene } = useThree()
  useEffect(() => {
    const paper = document.createElement('canvas'); paper.width = 4; paper.height = 256
    const pen = paper.getContext('2d')!, fade = pen.createLinearGradient(0, 0, 0, 256)
    fade.addColorStop(0, '#7cc4ea'); fade.addColorStop(0.16, '#a9daf0'); fade.addColorStop(0.3, '#d8eff5'); fade.addColorStop(1, '#d8eff5')
    pen.fillStyle = fade; pen.fillRect(0, 0, 4, 256)
    const t = new THREE.CanvasTexture(paper); t.colorSpace = THREE.SRGBColorSpace; scene.background = t
    return () => { scene.background = null; t.dispose() }
  }, [scene])
  const puff = useMemo(() => new THREE.IcosahedronGeometry(1, 2), []), white = useMemo(() => new THREE.MeshBasicMaterial({ color: '#ffffff', transparent: true, opacity: 0.92 }), [])
  return <>{([[-150, 25, -330, 1.1], [95, 34, -360, 1.35], [215, 19, -340, 0.8], [-20, 15, -420, 0.8]] as const).map(([x, y, z, s], n) => <group key={n} position={[x, y, z]} scale={s}>
    {[[0, 0, 15, 4.6], [-13, -1.2, 10, 3.2], [12, -1, 11, 3.5], [3, 2.6, 8, 4]].map(([a, b, w, h], k) => <mesh key={k} geometry={puff} material={white} position={[a, b, 0]} scale={[w, h, 3]} />)}</group>)}</>
}

const STONES: [number, number][] = [[-3.9, -1.7], [-1.3, -2.3], [1.3, -2.3], [3.9, -1.7], [-2.6, 1.9], [0, 2.3], [2.6, 1.9]]

export function Island({ world, still = false, children }: { world: World; still?: boolean; children?: ReactNode }) {
  const land = useMemo(landGeometry, []), pins = useRef(new Map<string, Pin>()).current
  const [moving, setMoving] = useState(false)
  useEffect(() => {
    const calm = matchMedia('(prefers-reduced-motion: reduce)'), look = () => setMoving(!still && !calm.matches && !document.hidden)
    look(); calm.addEventListener('change', look); document.addEventListener('visibilitychange', look)
    return () => { calm.removeEventListener('change', look); document.removeEventListener('visibilitychange', look) }
  }, [still])
  const pin = (id: string, x: number, y: number, z: number) => (node: HTMLElement | null) => { if (node) pins.set(id, { point: new THREE.Vector3(x, y, z), node }); else pins.delete(id) }
  return <div className="island">
    <Canvas flat shadows="percentage" dpr={[1, 2]} frameloop={moving ? 'always' : 'demand'} gl={{ antialias: true }} aria-hidden>
      <View /><Sky /><Follow pins={pins} />
      <hemisphereLight args={['#e9f7ff', '#d9c79a', 1.5]} />
      <directionalLight position={[-13, 21, 11]} intensity={2.2} color="#fff3da" castShadow shadow-mapSize={[2048, 2048]} shadow-bias={-0.0004} shadow-normalBias={0.03} shadow-radius={5}
        shadow-camera-left={-14} shadow-camera-right={14} shadow-camera-top={14} shadow-camera-bottom={-14} shadow-camera-far={60} />
      <Water moving={moving} />
      <mesh geometry={land} receiveShadow castShadow><meshStandardMaterial vertexColors flatShading roughness={0.95} /></mesh>
      <Places />
      {world.blocks.map((b, n) => <group key={b.id} position={[STONES[n][0], -0.05, STONES[n][1]]}><group scale={[1.75, 1.12, 1.3]}><Stone state={b.state} turn={STONES[n][0] * -0.05} /></group></group>)}
      {world.beings.map(b => { const [x, z] = at(b.desk), side = x < 0 ? 1 : -1
        return <group key={b.id}><On x={x} z={z} turn={-x * 0.035} size={1.5}><Creature {...b} /></On>
          <On x={x + side * 1.35} z={z - 0.15} turn={side * -0.35} size={1.12}><Desk /></On></group> })}
    </Canvas>
    <ul className="words" aria-label="The island">
      {world.beings.map(b => { const [x, z] = at(b.desk), under = z > 4 // words of the ones in front hang below them, so that they hide nobody
        return <li key={b.id} ref={pin(b.id, x, under ? groundAt(x, z) - 0.15 : groundAt(x, z) + 2.2, under ? z + 0.6 : z)} className={`being ${b.tone ?? ''} ${under ? 'under' : ''}`}><b>{b.name}</b><span><i aria-hidden>{b.icon}</i> {b.word}</span></li> })}
      {world.blocks.map((b, n) => <li key={b.id} ref={pin(b.id, STONES[n][0], 0.5, STONES[n][1] + 0.3)} className={`stone ${b.state}`}><small>{b.subject}</small><b>{b.value}</b></li>)}
    </ul>{children}</div>
}
