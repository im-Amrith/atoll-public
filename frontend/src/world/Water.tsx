import { useFrame } from '@react-three/fiber'
import { useMemo } from 'react'
import * as THREE from 'three'
import { height } from './map.ts'

const N = 256, WIDE = 120
const vertex = `varying vec3 at; void main() { vec4 w = modelMatrix * vec4(position, 1.0); at = w.xyz; gl_Position = projectionMatrix * viewMatrix * w; }`
const fragment = `
uniform float time; uniform sampler2D ground; uniform vec3 deep, open_, shallow, foam, far;
varying vec3 at;
float hash(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
float noise(vec2 p) { vec2 i = floor(p), f = fract(p); f = f * f * (3.0 - 2.0 * f);
  return mix(mix(hash(i), hash(i + vec2(1, 0)), f.x), mix(hash(i + vec2(0, 1)), hash(i + vec2(1, 1)), f.x), f.y); }
void main() {
  vec2 p = at.xz; vec2 uv = p / ${WIDE.toFixed(1)} + 0.5;
  float inside = step(0.0, uv.x) * step(uv.x, 1.0) * step(0.0, uv.y) * step(uv.y, 1.0);
  float down = mix(4.5, -texture2D(ground, uv).r, inside); // how deep it is here
  float wobble = (noise(p * 0.35 + time * 0.04) - 0.5) * 0.7;
  vec3 c = mix(shallow, open_, smoothstep(0.3, 2.4, down + wobble));
  c = mix(c, deep, smoothstep(2.4, 4.6, down + wobble));
  float dist = distance(cameraPosition, at), near = 1.0 - smoothstep(30.0, 110.0, dist);
  float lines = noise(p * vec2(0.5, 1.2) + vec2(time * 0.10, time * 0.04) + noise(p * 0.6 - time * 0.05) * 1.6);
  c += (smoothstep(0.67, 0.71, lines) * 0.06 - smoothstep(0.24, 0.19, lines) * 0.02) * near;
  float swell = sin(time * 0.45 + p.x * 0.22 + p.y * 0.17) * 0.05 + (noise(p * 1.4 + time * 0.08) - 0.5) * 0.16;
  c = mix(c, foam, 0.9 * (1.0 - smoothstep(0.05, 0.10, down + swell)));
  c = mix(c, foam, 0.4 * (1.0 - smoothstep(0.03, 0.07, abs(down - 0.42 + swell * 1.8))));
  c = mix(c, far, smoothstep(70.0, 520.0, dist));
  gl_FragColor = vec4(c, 1.0);
  #include <colorspace_fragment>
}`

/** The sea is scenery. It is the only thing that moves without a reason, and only while someone looks and wants motion. */
export function Water({ moving }: { moving: boolean }) {
  const paint = useMemo(() => {
    const data = new Float32Array(N * N)
    for (let j = 0; j < N; j++) for (let i = 0; i < N; i++) data[j * N + i] = height(((i + 0.5) / N - 0.5) * WIDE, ((j + 0.5) / N - 0.5) * WIDE)
    const ground = new THREE.DataTexture(data, N, N, THREE.RedFormat, THREE.FloatType)
    ground.minFilter = ground.magFilter = THREE.LinearFilter; ground.needsUpdate = true
    const c = (x: string) => ({ value: new THREE.Color(x) })
    return new THREE.ShaderMaterial({ vertexShader: vertex, fragmentShader: fragment, uniforms: { time: { value: 12 }, ground: { value: ground },
      deep: c('#2f95c4'), open_: c('#35b3cd'), shallow: c('#93e6d8'), foam: c('#ffffff'), far: c('#bfe6f2') } })
  }, [])
  useFrame((_, step) => { if (moving) paint.uniforms.time.value += Math.min(step, 0.1) })
  return <mesh rotation-x={-Math.PI / 2} material={paint}><circleGeometry args={[1100, 256]} /></mesh>
}
