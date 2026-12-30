import { Canvas, useFrame, useThree } from '@react-three/fiber'
import { Suspense, useCallback, useEffect, useMemo, useRef, useState, type RefObject } from 'react'
import * as THREE from 'three'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'
import type { Ripple, State } from '../api'
import { when } from '../Board'
import { Buildings, nameOf } from './Buildings'
import { Harbour as Port } from './Harbour'
import { course, type Harbour } from './ships.ts'
import { Character } from './Character'
import { Crowd } from './crowd.ts'
import { Ground } from './Ground'
import { BOARD, BUILDINGS, EMPTY, floor, height, HOME as START, HUT, POST, SIGN, slot, STONES, TABLE, type Point } from './map.ts'
import { Places } from './Places'
import { PostOffice } from './PostOffice'
import { Panel, type Chosen, type History } from './Panel'
import { covered, Plants } from './Plants'
import { Light, lightWay, long, PACE, StoneMark } from './Stones'
import { owners as whose, story, type Being, type Story } from './story.ts'
import { time } from './time'
import { Water } from './Water'
import './island.css'

const FOV = 41, TO = new THREE.Vector3(START.look.x, START.look.y, START.look.z)
/** Where the view starts. In a narrower window it stands further back, so that the island still fits. */
const homeFor = (size: { width: number; height: number }) => {
  const half = Math.tan((FOV * Math.PI) / 360) * (size.width / Math.max(1, size.height))
  return { at: new THREE.Vector3(START.x, START.y, START.z).sub(TO).multiplyScalar(Math.min(1.6, Math.max(1, 0.71 / half))).add(TO), to: TO.clone() }
}
const SUN = new THREE.Vector3(-20, 34, 20)
type Spot = { key: string; chosen: Chosen; label: string; at: () => { x: number; y: number; z: number } | null; tall: number; need: boolean; wide?: number }

function useQuiet() {
  const query = '(prefers-reduced-motion: reduce)'
  const [quiet, setQuiet] = useState(() => matchMedia(query).matches), [hidden, setHidden] = useState(document.hidden)
  useEffect(() => {
    const m = matchMedia(query), a = () => setQuiet(m.matches), b = () => setHidden(document.hidden)
    m.addEventListener('change', a); document.addEventListener('visibilitychange', b)
    return () => { m.removeEventListener('change', a); document.removeEventListener('visibilitychange', b) }
  }, [])
  return { quiet, hidden }
}

/** Turning, zooming and moving by hand, gliding to somebody and following them. Never under the ground. */
function Camera({ box, follow, still, open, waves }: { waves: string; box: RefObject<HTMLDivElement | null>; follow: (() => { x: number; y: number; z: number; face?: number; near?: number } | null) | null; still: boolean; open: boolean }) {
  const { camera, size } = useThree(), controls = useRef<OrbitControls | null>(null)
  const glide = useRef<{ t: number; from: THREE.Vector3; look: THREE.Vector3; home?: { at: THREE.Vector3; to: THREE.Vector3 }; way?: THREE.Vector3 } | null>(null)
  const before = useRef<{ at: THREE.Vector3; to: THREE.Vector3 } | null>(null), free = useRef(false), shift = useRef(0), lift = useRef(0)
  useEffect(() => {
    camera.position.copy(homeFor(size).at)
    const c = new OrbitControls(camera, box.current!)
    c.target.copy(TO); c.enableDamping = true; c.dampingFactor = 0.12; c.minDistance = 5; c.maxDistance = 95; c.maxPolarAngle = 1.42; c.minPolarAngle = 0.15; c.zoomSpeed = 0.8; c.rotateSpeed = 0.7
    c.touches = { ONE: THREE.TOUCH.ROTATE, TWO: THREE.TOUCH.DOLLY_PAN }
    c.update()
    c.addEventListener('start', () => { glide.current = null; free.current = false })
    controls.current = c
    const el = box.current!
    const key = (e: KeyboardEvent) => {
      if (!(e.target instanceof HTMLElement) || e.target.closest('.panel, input, textarea')) return
      const turn = { ArrowLeft: [-0.12, 0], ArrowRight: [0.12, 0], ArrowUp: [0, -0.08], ArrowDown: [0, 0.08] }[e.key], zoom = { '+': 0.88, '=': 0.88, '-': 1.14 }[e.key]
      if (!turn && !zoom) return
      e.preventDefault(); glide.current = null
      const s = new THREE.Spherical().setFromVector3(camera.position.clone().sub(c.target))
      if (turn) { s.theta += turn[0]; s.phi = Math.min(1.42, Math.max(0.15, s.phi + turn[1])) }
      if (zoom) s.radius = Math.min(95, Math.max(5, s.radius * zoom))
      camera.position.setFromSpherical(s).add(c.target)
    }
    el.addEventListener('keydown', key)
    return () => { c.dispose(); el.removeEventListener('keydown', key) }
  }, [camera, box]) // eslint-disable-line
  useEffect(() => {
    const c = controls.current
    if (!c) return
    if (follow) {
      before.current ??= { at: camera.position.clone(), to: c.target.clone() }
      // from the front, and from a side where no tree is in the way
      const who = follow(), now = camera.position.clone().sub(c.target), near = who?.near ?? 13, face = who?.face ?? Math.atan2(now.x, now.z)
      const best = who ? [0.35, -0.35, 0, 0.8, -0.8, 1.3, -1.3].map(d => ({ d, bad: covered(who, { x: who.x + Math.sin(face + d) * near, z: who.z + Math.cos(face + d) * near }) })).reduce((a, b) => (b.bad < a.bad ? b : a)).d : 0
      const away = new THREE.Vector3(Math.sin(face + best), 0, Math.cos(face + best))
      glide.current = { t: 0, from: camera.position.clone(), look: c.target.clone(), way: away.multiplyScalar(near).setY(near * 0.44) }
    } else if (before.current) {
      glide.current = { t: 0, from: camera.position.clone(), look: c.target.clone(), home: before.current }
      before.current = null
    }
  }, [follow]) // eslint-disable-line
  // a change starts to spread: show the whole way of the light, until somebody is clicked
  const known = useRef<string | null>(null)
  useEffect(() => {
    const fresh = known.current !== null && waves.split(' ').some(w => w && !known.current!.split(' ').includes(w)), c = controls.current
    known.current = waves
    if (fresh && c && !follow) glide.current = { t: 0, from: camera.position.clone(), look: c.target.clone(), home: homeFor(size) }
  }, [waves]) // eslint-disable-line
  useFrame((_, step) => {
    const c = controls.current
    if (!c) return
    const goal = follow?.(), g = glide.current
    if (g) {
      g.t = Math.min(1, still ? 1 : g.t + step / 1.3)
      const e = g.t * g.t * (3 - 2 * g.t)
      const to = g.home?.to ?? (goal ? new THREE.Vector3(goal.x, goal.y + 0.7, goal.z) : c.target), at = g.home?.at ?? to.clone().add(g.way!)
      camera.position.lerpVectors(g.from, at, e); c.target.lerpVectors(g.look, to, e)
      if (g.t === 1) glide.current = null
    } else if (goal) { // keep up with somebody who walks
      const d = new THREE.Vector3(goal.x, goal.y + 0.7, goal.z).sub(c.target).multiplyScalar(Math.min(1, step * 6))
      if (d.length() < 3) { c.target.add(d); camera.position.add(d) }
    }
    const r = Math.hypot(c.target.x, c.target.z)
    if (r > 27) { c.target.x *= 27 / r; c.target.z *= 27 / r }
    c.update()
    camera.position.y = Math.max(camera.position.y, floor(camera.position.x, camera.position.z) + 1.3, 1.3)
    // the panel covers the right side, so the middle of the picture moves to the left
    const want = open && size.width > 800 ? 190 : 0
    shift.current += (want - shift.current) * Math.min(1, still ? 1 : step * 5)
    // on a phone the panel covers the lower part, so the middle moves up
    lift.current += ((open && size.width <= 800 ? size.height * 0.26 : 0) - lift.current) * Math.min(1, still ? 1 : step * 5)
    ;(camera as THREE.PerspectiveCamera).setViewOffset(size.width, size.height, Math.round(shift.current), Math.round(lift.current), size.width, size.height)
  }, -1)
  return null
}

/** Puts the real buttons, the hover card and the labels where the things are on the screen, without overlapping labels. */
function Over({ spots, layer }: { spots: Spot[]; layer: RefObject<HTMLDivElement | null> }) {
  const v = useMemo(() => new THREE.Vector3(), [])
  useFrame(({ camera, size }) => {
    if (!layer.current) return
    const labels: { el: HTMLElement; x: number; y: number; w: number; h: number }[] = []
    for (const s of spots) {
      const at = s.at(), button = layer.current.querySelector<HTMLElement>(`[data-key="${s.key}"]`), label = layer.current.querySelector<HTMLElement>(`[data-label="${s.key}"]`)
      if (!button) continue
      let shown = false, x = 0, y = 0, tall = 0, top = 0
      if (at) {
        v.set(at.x, at.y + s.tall, at.z).project(camera); top = (0.5 - v.y / 2) * size.height
        v.set(at.x, at.y, at.z).project(camera); x = (v.x / 2 + 0.5) * size.width; y = (0.5 - v.y / 2) * size.height; tall = y - top
        shown = v.z < 1 && x > -40 && x < size.width + 40 && y > -20 && top < size.height + 20
      }
      // out of the picture: the keyboard still reaches it, at the edge where it is. A mouse does not
      button.style.visibility = at ? 'visible' : 'hidden'; button.style.pointerEvents = shown ? 'auto' : 'none'
      const asked = !!at && !shown && button.matches(':focus-visible')
      if (label) label.style.visibility = shown || asked ? 'visible' : 'hidden'
      if (!at) continue
      if (!shown) {
        const behind = v.z >= 1; x = Math.min(size.width - 24, Math.max(24, behind ? size.width - x : x)); y = behind ? size.height - 24 : Math.min(size.height - 24, Math.max(60, y)); top = y - 24; tall = 24
        if (label && asked) labels.push({ el: label, x, y: top - 8, w: label.offsetWidth, h: label.offsetHeight })
        button.style.width = button.style.height = '28px'; button.style.transform = `translate(${x - 14}px, ${y - 14}px)`; button.style.zIndex = '0'
        continue
      }
      const wide = Math.max(28, tall * (s.wide ?? 0.95)), high = Math.max(28, tall)
      button.style.width = wide + 'px'; button.style.height = high + 'px'; button.style.zIndex = String(Math.round(10000 - v.z * 9000))
      button.style.transform = `translate(${x - wide / 2}px, ${y - tall / 2 - high / 2}px)`
      if (label) labels.push({ el: label, x, y: top - 8, w: label.offsetWidth, h: label.offsetHeight })
    }
    labels.sort((a, b) => b.y - a.y)
    const done: typeof labels = []
    for (const l of labels) {
      l.x = Math.min(size.width - l.w / 2 - 6, Math.max(l.w / 2 + 6, l.x)); l.y = Math.max(l.h + 6, l.y)
      for (let again = 0; again < 8; again++) { const hit = done.find(d => Math.abs(d.x - l.x) < (d.w + l.w) / 2 + 4 && l.y > d.y - d.h - 4 && l.y - l.h < d.y + 4); if (!hit) break; l.y = hit.y - hit.h - 5 }
      done.push(l)
      l.el.style.transform = `translate(${Math.round(l.x - l.w / 2)}px, ${Math.round(l.y - l.h)}px)`
    }
  })
  return null
}

/** Moves everybody towards the place that the story gives them. */
function Move({ now, crowd, still, reached }: { now: Story; crowd: RefObject<Crowd>; still: boolean; reached: (b: Being) => boolean }) {
  useFrame((_, step) => {
    const c = crowd.current
    for (const b of now.beings) {
      const w = c.all.get(b.id)
      if (!w) continue
      if (still) { if (w.to !== b.slot) c.put(b.id, b.slot) } else if (w.to !== b.slot && !(b.pose === 'told' && !reached(b)) && ![...c.all.values()].some(o => o !== w && o.to === b.slot)) c.send(b.id, b.slot)
      w.halted = b.pose === 'told' && reached(b)
      const stone = now.stones.find(s => s.id === b.stone)
      if (w.halted && stone) { const at = STONES[stone.at]; c.look(b.id, Math.atan2(at.x - w.x, at.z - w.z), step) } else if (!w.moving) c.look(b.id, slotFace(w.to), step)
    }
    if (!still) { const long = Math.min(step, 0.12) * time.speed, n = Math.ceil(long / 0.034); for (let i = 0; i < n; i++) c.step(long / n) }
  }, -2)
  return null
}
const slotFace = (id: string) => slot(id).face

export function Island({ state, ripples, onAct, history, ready, harbour, past, jump, letters = 0 }: { letters?: number; harbour?: Harbour; past?: boolean; jump?: number; state: State; ripples: Ripple[]; history?: History; onAct: (what: string, id: string) => void | Promise<unknown>; ready?: () => void }) {
  const { quiet, hidden } = useQuiet(), box = useRef<HTMLDivElement>(null), layer = useRef<HTMLDivElement>(null)
  const [hover, setHover] = useState<string | null>(null), [chosen, setChosen] = useState<Chosen | null>(null)
  const now = useMemo(() => story(state, ripples, state.now, harbour), [state, ripples, harbour])
  const crowd = useRef(new Crowd())
  // people walk in from the beach in front. Everybody else is already there when the page opens
  const first = useRef(true), jumped = useRef(jump)
  // the slider was moved by hand: everybody is simply where they were at that time
  if (jumped.current !== jump) { jumped.current = jump; crowd.current.all.clear(); first.current = true }
  for (const b of now.beings) if (!crowd.current.all.has(b.id)) crowd.current.put(b.id, b.kind === 'person' && !first.current && !quiet ? 'gate' : b.slot)
  for (const id of [...crowd.current.all.keys()]) if (!now.beings.some(b => b.id === id)) crowd.current.remove(id)
  first.current = false

  // the light runs over the paths. Nobody turns before it arrives
  const ways = useRef(new Map<string, { way: Point[]; since: number; length: number }>()), waysOf = useRef(jump)
  if (waysOf.current !== jump) { waysOf.current = jump; ways.current.clear() }
  for (const w of now.waves) for (const { id, since } of w.to) {
    const key = w.ripple + id, stone = now.stones.find(s => s.id === w.stone), who = crowd.current.all.get(id)
    if (!ways.current.has(key) && stone && who) { const way = lightWay(stone, who.to, { x: who.x, z: who.z }); ways.current.set(key, { way, since, length: long(way) }) }
  }
  const lights = now.waves.flatMap(w => w.to.map(({ id }) => ({ id, key: w.ripple + id, ...ways.current.get(w.ripple + id)! }))).filter(l => l.way)
  const reached = useCallback((b: Being) => { const l = b.change && ways.current.get(b.change.ripple + b.id); return !l || quiet || time.now() - l.since > (l.length / PACE) * 1000 }, [quiet])

  const at = useCallback((c: Chosen) => {
    if (c.kind === 'being') { const w = crowd.current.all.get(c.id); return w ? { x: w.x, y: floor(w.x, w.z), z: w.z, face: w.moving && !w.halted ? undefined : slotFace(w.to) } : null }
    if (c.kind === 'stone') { const s = now.stones.find(x => x.id === c.id), p = s && STONES[s.at]; return p ? { x: p.x, z: p.z, y: height(p.x, p.z) + p.low, face: 0, near: 14 } : null }
    if (c.kind === 'ship') { const s = now.ships.find(x => x.id === c.id), p = s && course(s, time.now(), quiet); return p ? { ...p, y: 0.2, face: 0.3, near: s.kind === 'import' ? 19 : 13 } : null }
    if (c.id === 'harbour') return { x: HUT.x, z: HUT.z, y: height(HUT.x, HUT.z) + 0.4, face: 0.5, near: 20 }
    if (c.id === 'table') return { ...TABLE, y: height(TABLE.x, TABLE.z) + 0.6, face: 0, near: 14 }
    if (c.id === 'post') return { ...POST, y: height(POST.x, POST.z) + 0.7, face: 0, near: 13 }
    if (c.id === 'plaza') return { ...BOARD, y: height(BOARD.x, BOARD.z) + 0.6, face: 0.3, near: 13 }
    const b = BUILDINGS.find(x => x.id === c.id)
    return b ? { x: b.x, y: height(b.x, b.z) + 0.6, z: b.z, face: b.turn, near: 17 } : null
  }, [now, quiet])
  const latest = useRef(at); latest.current = at
  const follow = useMemo(() => (chosen ? () => latest.current(chosen) : null), [chosen])
  useEffect(() => { if (chosen && chosen.kind !== 'place' && !at(chosen)) setChosen(null) }, [chosen, at])
  const close = useCallback(() => { const key = chosen && chosen.kind + chosen.id; setChosen(null); setTimeout(() => layer.current?.querySelector<HTMLElement>(`[data-key="${key}"]`)?.focus({ preventScroll: true }), 0) }, [chosen])

  const owners = useMemo(() => whose(state.agents), [state.agents])
  const spots = useMemo<Spot[]>(() => [
    ...now.beings.map((b): Spot => ({ key: 'being' + b.id, chosen: { kind: 'being', id: b.id }, label: `${b.name}, ${b.kind === 'ai' ? `${b.owner}’s AI` : 'teammate'}: ${b.word}`, at: () => latest.current({ kind: 'being', id: b.id }), tall: 1.75, need: b.pose === 'needs' })),
    ...now.stones.map((s): Spot => ({ key: 'stone' + s.id, chosen: { kind: 'stone', id: s.id }, label: `Decision, ${s.look}: ${s.card.subject}, ${s.card.value || s.card.text}`, at: () => latest.current({ kind: 'stone', id: s.id }), tall: SIGN.high, wide: SIGN.wide / SIGN.high, need: false })),
    ...now.ships.map((s): Spot => ({ key: 'ship' + s.id, chosen: { kind: 'ship', id: s.id }, label: `${s.kind === 'import' ? 'Ship' : s.kind === 'merge' ? 'Two rowing boats' : 'Rowing boat'}: ${s.title}. ${s.far}`, at: () => latest.current({ kind: 'ship', id: s.id }), tall: s.kind === 'import' ? 4.6 : 1, wide: s.kind === 'import' ? 0.95 : s.kind === 'merge' ? 4 : 2.2, need: false })),
    { key: 'placetable', chosen: { kind: 'place', id: 'table' }, label: now.table ? `Round table: they disagree about ${now.table.cards[0].subject}, ${now.table.cards.map(c => c.value || c.text).join(' or ')}` : 'Round table', at: () => ({ ...TABLE, y: height(TABLE.x, TABLE.z) }), tall: now.table ? 3 : 1, wide: 1.1, need: false },
    { key: 'placepost', chosen: { kind: 'place', id: 'post' }, label: letters ? `Post office: ${letters} ${letters === 1 ? 'letter waits' : 'letters wait'} for you` : 'Post office', at: () => ({ ...POST, y: height(POST.x, POST.z) }), tall: 2.4, wide: 1, need: false },
    { key: 'placeharbour', chosen: { kind: 'place', id: 'harbour' }, label: 'Harbour', at: () => ({ x: HUT.x, z: HUT.z, y: height(HUT.x, HUT.z) }), tall: 3, wide: 1, need: false },
    { key: 'emptyship', chosen: { kind: 'place', id: 'harbour' }, label: 'Empty ship', at: () => ({ ...EMPTY.ship, y: 0 }), tall: 4.6, wide: 0.95, need: false },
    { key: 'emptyboat', chosen: { kind: 'place', id: 'harbour' }, label: 'Empty rowing boat', at: () => ({ ...EMPTY.boat, y: 0 }), tall: 0.8, wide: 2.6, need: false },
    { key: 'placeplaza', chosen: { kind: 'place', id: 'plaza' }, label: 'All decisions', at: () => ({ ...BOARD, y: height(BOARD.x, BOARD.z) }), tall: 1.9, wide: 1.4, need: false },
    ...BUILDINGS.map((b): Spot => { const p = { x: b.x + Math.sin(b.turn) * -0.55, y: height(b.x, b.z) + 3.1, z: b.z - Math.cos(b.turn) * 0.55 }; return { key: 'place' + b.id, chosen: { kind: 'place', id: b.id }, label: nameOf(b, owners), at: () => p, tall: 1, wide: 4.6, need: false } }),
  ], [now, owners])
  const hovered = spots.find(s => s.key === hover), overStone = now.stones.find(s => s.id === hovered?.chosen.id), overShip = hovered?.chosen.kind === 'ship' ? now.ships.find(s => s.id === hovered.chosen.id) : undefined
  const chosenBeing = now.beings.find(b => b.id === chosen?.id), walker = chosenBeing && crowd.current.all.get(chosenBeing.id)

  // a drag that starts on a button turns the camera. Only a press without moving opens something
  const press = useRef<{ x: number; y: number; key: string | null } | null>(null)
  return (
    <div className={past ? 'island past' : 'island'} onKeyDown={e => { if (e.key === 'Escape' && chosen) { e.stopPropagation(); close() } }}>
    <div className="view" ref={box} tabIndex={0} role="application" aria-label="The island. Tab goes through everybody and everything on it. Arrow keys turn, plus and minus zoom, Escape goes back."
      onPointerDown={e => { press.current = { x: e.clientX, y: e.clientY, key: (e.target as HTMLElement).closest?.('[data-key]')?.getAttribute('data-key') ?? null } }}
      onPointerUp={e => { const p = press.current; press.current = null; if (p?.key && e.button === 0 && Math.hypot(e.clientX - p.x, e.clientY - p.y) < 6) { const s = spots.find(x => x.key === p.key); if (s) setChosen(s.chosen) } }}>
      <Canvas shadows dpr={[1, 1.6]} camera={{ fov: FOV, near: 0.4, far: 1400, position: [START.x, START.y, START.z] }} frameloop={hidden ? 'never' : 'always'} gl={{ antialias: true, powerPreference: 'high-performance', toneMapping: THREE.NeutralToneMapping, toneMappingExposure: 1.02 }}>
        <color attach="background" args={['#bfe6f2']} />
        <hemisphereLight args={['#dff3ff', '#d8c493', 1.55]} />
        <directionalLight position={SUN} intensity={2.7} color="#ffedcb" castShadow shadow-mapSize={[4096, 4096]} shadow-bias={-0.0004} shadow-normalBias={0.05} shadow-radius={5}
          shadow-camera-left={-34} shadow-camera-right={34} shadow-camera-top={34} shadow-camera-bottom={-34} shadow-camera-near={1} shadow-camera-far={100} />
        <Camera box={box} follow={follow} still={quiet} open={!!chosen} waves={now.waves.map(w => w.ripple).join(' ')} />
        <Water moving={!quiet && !hidden} />
        <Ground />
        <Move now={now} crowd={crowd} still={quiet} reached={reached} />
        <Suspense fallback={null}>
          <Plants /><Buildings owners={owners} /><Places table={now.table} /><PostOffice letters={letters} /><Port ships={now.ships} still={quiet} lit={hover?.startsWith('ship') ? hover.slice(4) : chosen?.kind === 'ship' ? chosen.id : null} />
          {now.stones.map(s => <StoneMark key={s.id} stone={s} lit={hover === 'stone' + s.id || chosen?.id === s.id} flash={now.waves.find(w => w.stone === s.id)?.since ?? null} />)}
          <Ready done={ready} />
        </Suspense>
        {now.beings.map(b => <Suspense key={b.id} fallback={null}><Character being={b} crowd={crowd} still={quiet} lit={hover === 'being' + b.id || chosen?.id === b.id} reached={reached(b)} /></Suspense>)}
        {lights.map(l => <Light key={l.key} way={l.way} since={l.since} still={quiet} />)}
        <Over spots={spots} layer={layer} />
      </Canvas>
      <div className="over" ref={layer}>
        {spots.map(s => <button key={s.key} data-key={s.key} aria-label={s.label} onPointerEnter={e => e.pointerType === 'mouse' && setHover(s.key)} onPointerLeave={() => setHover(h => (h === s.key ? null : h))}
          onFocus={e => e.target.matches(':focus-visible') && setHover(s.key)} onBlur={() => setHover(h => (h === s.key ? null : h))} onClick={e => { if (e.detail === 0) setChosen(s.chosen) }} />)}
        {spots.map(s => {
          const b = s.chosen.kind === 'being' ? now.beings.find(x => x.id === s.chosen.id) : undefined, over = hover === s.key && chosen?.id !== s.chosen.id
          const order = b?.change && b.change.status !== 'planned' && reached(b) ? b.change : null
          if (!over && !s.need && !order) return null
          return <div key={s.key} data-label={s.key} className={over ? 'tag full' : s.need ? 'tag need' : `tag order ${order!.status}`} aria-hidden>
            {over && b ? <>{order && <i className={order.status}>{order.status === 'confirmed' ? '✓' : order.order}</i>}<b>{b.name}</b><small>{b.kind === 'ai' ? `${b.owner}’s AI` : 'Teammate'}</small><span>{b.word}</span><small>{b.since ? when(b.since, state.now) : ''}</small></>
              : over && overStone ? <><b>{overStone.card.subject}: {overStone.card.value || overStone.card.text}</b><small>{overStone.look === 'agreed' ? '✓ Agreed' : overStone.look === 'waiting' ? '? Waits for a person' : overStone.look === 'changing' ? '↻ Changing: somebody has to catch up' : '! Disputed'}</small></>
                : over && overShip ? <><b>{overShip.title}</b><small>{overShip.what}</small><span>{overShip.far}</span><small>Started by you, {when(overShip.since, state.now)}. Only you see this</small></>
                : over && s.key.startsWith('empty') ? <><b>Empty</b><small>Only scenery</small></>
                : over ? <b>{s.label}</b>
                  : s.need ? <>✋ {b!.name} needs {b!.mine ? 'you' : b!.owner}</> : order!.status === 'confirmed' ? '✓' : order!.order}
          </div>
        })}
        {now.more > 0 && <p className="more">{now.more} more {now.more === 1 ? 'AI is' : 'AIs are'} in the list.</p>}
      </div>
    </div>
      {chosen && <Panel chosen={chosen} being={chosenBeing} ship={chosen.kind === 'ship' ? now.ships.find(s => s.id === chosen.id) : undefined} letters={letters} table={now.table} ships={now.ships} moreShips={now.moreShips} stone={now.stones.find(s => s.id === chosen.id)} state={state} ripples={ripples} beings={now.beings} on_the_way={!!walker?.moving && !walker.halted} name={spots.find(s => s.chosen.id === chosen.id)?.label ?? ''} onOpen={setChosen} onClose={close} onAct={onAct} history={history} />}
    </div>
  )
}
function Ready({ done }: { done?: () => void }) { useEffect(() => { done?.() }, [done]); return null }
