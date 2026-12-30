import { useMemo } from 'react'
import * as THREE from 'three'
import { along, CENTRE, height, PATHS, shore, BUILDINGS, place } from './map.ts'

export const SIZE = 84
const GRID = 210, SMALL = 512, LARGE = 2048

const mix = (a: number[], b: number[], t: number) => a.map((x, i) => x + (b[i] - x) * Math.min(1, Math.max(0, t)))
const SAND = [246, 226, 182], WET = [226, 200, 152], GRASS = [134, 204, 128], DEEP = [98, 180, 116], TOP = [176, 216, 132]

/** The colours of the ground, painted once: sand, grass, hills, paths and the paved plaza. */
function paint() {
  const small = document.createElement('canvas'); small.width = small.height = SMALL
  const s = small.getContext('2d')!, pixels = s.createImageData(SMALL, SMALL)
  for (let j = 0; j < SMALL; j++) for (let i = 0; i < SMALL; i++) {
    const x = (i / SMALL - 0.5) * SIZE, z = (j / SMALL - 0.5) * SIZE, e = Math.hypot(x, z) / shore(Math.atan2(z, x)), h = height(x, z)
    const patch = Math.sin(x * 0.42 + Math.sin(z * 0.31) * 2) * Math.cos(z * 0.37 + Math.sin(x * 0.27) * 1.6)
    let c = mix(GRASS, DEEP, patch * 0.55 + 0.25)
    c = mix(c, TOP, (h - 2.4) / 4)
    const edge = e + 0.02 * Math.sin(Math.atan2(z, x) * 23) + 0.012 * patch
    if (edge > 0.8) c = mix(c, SAND, (edge - 0.8) / 0.012)
    if (h < 0.16) c = mix(c, WET, (0.16 - h) / 0.12)
    pixels.data.set([...c, 255], (j * SMALL + i) * 4)
  }
  s.putImageData(pixels, 0, 0)
  const big = document.createElement('canvas'); big.width = big.height = LARGE
  const g = big.getContext('2d')!, k = LARGE / SIZE, at = (v: number) => (v / SIZE + 0.5) * LARGE
  g.imageSmoothingQuality = 'high'
  g.drawImage(small, 0, 0, LARGE, LARGE)
  g.lineCap = g.lineJoin = 'round'
  const lines = [...PATHS.filter(p => !p[1].startsWith('pier')).map(([a, b]) => along([a, b])), ...BUILDINGS.map(b => [place(b, 0, 4.4), place(b, 0, 2.6)])]
  for (const [width, colour] of [[2.3, '#d3b57e'], [2.0, '#efd6a4'], [1.2, '#f5e0b4']] as const) {
    g.lineWidth = width * k; g.strokeStyle = colour
    for (const line of lines) { g.beginPath(); line.forEach((p, i) => (i ? g.lineTo(at(p.x), at(p.z)) : g.moveTo(at(p.x), at(p.z)))); g.stroke() }
  }
  // the plaza: rings of paving stones
  const disc = (r: number, colour: string) => { g.beginPath(); g.arc(at(CENTRE.x), at(CENTRE.z), r * k, 0, 7); g.fillStyle = colour; g.fill() }
  disc(10.1, '#c9b28c')
  for (const [r0, r1, n] of [[8.75, 9.9, 52], [7.6, 8.65, 46], [6.5, 7.5, 40], [5.35, 6.4, 34], [4.2, 5.25, 28], [3.05, 4.1, 20], [1.9, 2.95, 14], [0.95, 1.8, 8], [0, 0.85, 1]]) for (let i = 0; i < n; i++) {
    const a = (i / n) * Math.PI * 2 + r0, b = a + (Math.PI * 2) / n - 0.07 / Math.max(r1, 0.4)
    g.beginPath(); g.arc(at(CENTRE.x), at(CENTRE.z), r1 * k, a, n === 1 ? a + 7 : b); if (n > 1) g.arc(at(CENTRE.x), at(CENTRE.z), r0 * k, b, a, true); g.closePath()
    g.fillStyle = ['#eadfc8', '#e3d5ba', '#f0e7d3', '#ddd0b8'][(i * 7 + n) % 4]; g.fill()
  }
  const map = new THREE.CanvasTexture(big)
  map.colorSpace = THREE.SRGBColorSpace; map.anisotropy = 8
  return map
}

export function Ground() {
  const [shape, colour] = useMemo(() => {
    const shape = new THREE.PlaneGeometry(SIZE, SIZE, GRID, GRID).rotateX(-Math.PI / 2), p = shape.attributes.position
    for (let i = 0; i < p.count; i++) p.setY(i, height(p.getX(i), p.getZ(i)))
    shape.computeVertexNormals()
    return [shape, paint()]
  }, [])
  return <mesh geometry={shape} receiveShadow castShadow><meshStandardMaterial map={colour} roughness={1} metalness={0} /></mesh>
}
