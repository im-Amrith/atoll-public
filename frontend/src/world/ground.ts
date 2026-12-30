/** The shape of the ring, as plain numbers, so that everything can be placed on it. x and z are the ground, y is up. */
import * as THREE from 'three'

export const at = (degrees: number, r = 8.7): [number, number] => {
  const t = degrees * Math.PI / 180
  return [Math.cos(t) * r, Math.sin(t) * r]
}
export const GATE = 44 // the opening of the ring, in degrees. 90 is nearest to the viewer

const wave = (t: number) => Math.sin(t * 3 + 1) * 0.35 + Math.sin(t * 5 + 0.4) * 0.22 + Math.sin(t * 11) * 0.1
export const middle = (t: number) => 8.7 + Math.sin(t * 2 + 0.6) * 0.28
export const half = (t: number) => {
  const away = Math.abs(((t * 180 / Math.PI - GATE + 540) % 360) - 180) // degrees from the opening
  return (2.75 + wave(t)) * Math.min(1, Math.max(0, (away - 4.5) / 11)) ** 0.5
}
const smooth = (a: number, b: number, x: number) => { const k = Math.min(1, Math.max(0, (x - a) / (b - a))); return k * k * (3 - 2 * k) }

export function groundAt(x: number, z: number) {
  const r = Math.hypot(x, z), t = Math.atan2(z, x), h = half(t)
  if (h < 0.05) return -0.6
  const k = 1 - Math.abs(r - middle(t)) / h
  return -0.55 + smooth(-0.25, 0.22, k) * 0.78 + smooth(0.26, 0.42, k) * 0.42
}

const noise = (x: number, z: number) => Math.sin(x * 12.9898 + z * 78.233) * 43758.5453 % 1

/** The ring as one soft surface. The colour follows the height: wet sand, sand, grass. */
export function landGeometry() {
  const around = 360, across = 44, place: number[] = [], paint: number[] = [], faces: number[] = []
  const steps: [number, THREE.Color][] = [[-0.1, '#d9c08c'], [0.06, '#ecd9a6'], [0.16, '#f8ebc6'], [0.29, '#f3e6b8'], [0.36, '#b9d183'], [0.56, '#8fc56f'], [0.72, '#86bf69']].map(([y, c]) => [y as number, new THREE.Color(c as string)])
  const c = new THREE.Color()
  for (let i = 0; i <= around; i++) for (let j = 0; j <= across; j++) {
    const t = i / around * Math.PI * 2, r = middle(t) + (j / across * 2 - 1) * (half(t) * 1.25 + 0.1)
    const x = Math.cos(t) * r, z = Math.sin(t) * r, y = groundAt(x, z)
    place.push(x, y + (y > 0.4 ? Math.sin(x * 2.3) * Math.cos(z * 2.1) * 0.03 : 0), z)
    const tone = y + noise(Math.round(x * 6), Math.round(z * 6)) * 0.02, n = steps.findIndex(s => s[0] > tone)
    if (n <= 0) c.copy(steps[n < 0 ? steps.length - 1 : 0][1])
    else c.copy(steps[n - 1][1]).lerp(steps[n][1], (tone - steps[n - 1][0]) / (steps[n][0] - steps[n - 1][0]))
    paint.push(c.r, c.g, c.b)
    if (i < around && j < across) { const a = i * (across + 1) + j, b = a + across + 1; faces.push(a, b, a + 1, b, b + 1, a + 1) }
  }
  const g = new THREE.BufferGeometry()
  g.setAttribute('position', new THREE.Float32BufferAttribute(place, 3))
  g.setAttribute('color', new THREE.Float32BufferAttribute(paint, 3))
  g.setIndex(faces); g.computeVertexNormals()
  return g
}
