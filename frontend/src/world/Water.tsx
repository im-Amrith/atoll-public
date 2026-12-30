import { useFrame } from '@react-three/fiber'
import { useMemo } from 'react'
import * as THREE from 'three'

const vertex = `varying vec3 at; void main() { vec4 w = modelMatrix * vec4(position, 1.0); at = w.xyz; gl_Position = projectionMatrix * viewMatrix * w; }`
const fragment = `
uniform float time; uniform vec3 deep, open_, shallow, lagoon, foam, far;
varying vec3 at;
float hash(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
float noise(vec2 p) { vec2 i = floor(p), f = fract(p); f = f * f * (3.0 - 2.0 * f);
  return mix(mix(hash(i), hash(i + vec2(1, 0)), f.x), mix(hash(i + vec2(0, 1)), hash(i + vec2(1, 1)), f.x), f.y); }
void main() {
  vec2 p = at.xz; float r = length(p), t = atan(p.y, p.x);
  float edge = 8.7 + sin(t * 2.0 + 0.6) * 0.28, away = r - edge;
  float wobble = (noise(p * 0.55 + time * 0.05) - 0.5) * 1.3;
  vec3 c = mix(shallow, open_, smoothstep(3.0, 8.0, away + wobble));
  c = mix(c, deep, smoothstep(8.0, 34.0, away + wobble * 2.0));
  vec3 inside = mix(shallow, lagoon, smoothstep(2.4, 6.0, -away + wobble * 0.6));
  c = away < 0.0 ? inside : c;
  float dist = distance(cameraPosition, at);
  // quiet ripples, wider far away so that they never flicker
  vec2 q = p * vec2(0.55, 1.5) + vec2(time * 0.12, time * 0.05);
  float lines = noise(q + noise(p * 0.7 - time * 0.06) * 1.6);
  float near = 1.0 - smoothstep(26.0, 85.0, dist);
  c += (smoothstep(0.66, 0.70, lines) * 0.055 - smoothstep(0.25, 0.20, lines) * 0.018) * near;
  // two soft lines of foam around the beach
  float w = sin(t * 3.0 + 1.0) * 0.35 + sin(t * 5.0 + 0.4) * 0.22 + sin(t * 11.0) * 0.1;
  float gate = abs(mod(degrees(t) - 44.0 + 540.0, 360.0) - 180.0);
  float shore = abs(away) - (2.75 + w) * sqrt(clamp((gate - 4.5) / 11.0, 0.0, 1.0)) * 1.02;
  float swell = sin(time * 0.35 + t * 2.0) * 0.07 + (noise(p * 1.7 + time * 0.1) - 0.5) * 0.28;
  float open = smoothstep(9.0, 14.0, gate);
  c = mix(c, foam, open * 0.85 * (1.0 - smoothstep(0.10, 0.19, abs(shore - 0.12 + swell))));
  c = mix(c, foam, open * 0.32 * (1.0 - smoothstep(0.05, 0.12, abs(shore - 0.62 + swell * 1.6))));
  c = mix(c, far, smoothstep(40.0, 420.0, dist));
  gl_FragColor = vec4(c, 1.0);
  #include <colorspace_fragment>
}`

/** The sea is scenery. It is the only thing that may move without an event, and only while someone looks and wants motion. */
export function Water({ moving }: { moving: boolean }) {
  const paint = useMemo(() => new THREE.ShaderMaterial({ vertexShader: vertex, fragmentShader: fragment, uniforms: {
    time: { value: 12 }, deep: { value: new THREE.Color('#2f93c0') }, open_: { value: new THREE.Color('#3aabc6') }, shallow: { value: new THREE.Color('#8fe3d6') },
    lagoon: { value: new THREE.Color('#3cc4c4') }, foam: { value: new THREE.Color('#ffffff') }, far: { value: new THREE.Color('#7cc0de') } } }), [])
  useFrame((_, step) => { if (moving) paint.uniforms.time.value += Math.min(step, 0.1) })
  return <mesh rotation-x={-Math.PI / 2} material={paint}><circleGeometry args={[900, 96]} /></mesh>
}
