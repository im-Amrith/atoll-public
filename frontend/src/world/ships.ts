// The honest part of the harbour: this person's own imports and moves go in, ships come out. The same input always gives the same answer.
// A ship sails only because something began or ended, and where it is follows from that time alone. So a replay shows the same.
import { ANCHORS, BOATS, DOCK, type Point } from './map.ts'

export type Harbour = {
  imports: { id: string; kind: string; name: string; state: string; parts: number; read: number; waiting: number; kept: number; started_at: number; left_at: number | null; groups: Partial<Record<Group, number>>; past?: boolean }[]
  moves: { id: string; goal: string; state: string; round: number; agent: string | null; agent_id: string | null; made_at: number; questions: number; score: number; passed: boolean; merge: boolean; done_at: number | null; left_at: number | null }[]
}
export type Group = 'likely' | 'open' | 'maybe'
export type Ship = {
  id: string; kind: 'import' | 'move' | 'merge'
  /** Which mooring. For large ships 0 is the dock, and the others wait at anchor. */
  berth: number
  title: string; what: string
  /** How far it is, in words. */
  far: string
  since: number; left: number | null
  crates: { group: Group; name: string; many: number }[]
  /** The button for the next step. */
  next: string
  agent: string | null; aboard: boolean
}
export const NOTHING: Harbour = { imports: [], moves: [] }
export const SAIL = 14_000 // how long a ship takes to come in, and to leave
const GROUPS: [Group, string][] = [['likely', 'Likely decisions'], ['open', 'Open questions and ruled-out ideas'], ['maybe', 'Maybe']]
const KINDS: Record<string, string> = { slack: 'A Slack export', github: 'Issues and pull requests from GitHub', whatsapp: 'A WhatsApp export' }
const many = (n: number, one: string) => `${n} ${one}${n === 1 ? '' : 's'}`

export function ships(h: Harbour, now: number): { ships: Ship[]; more: number } {
  const here = (since: number, left: number | null) => since <= now && (left === null || now - left < SAIL)
  const large = h.imports.filter(i => here(i.started_at, i.left_at)).sort((a, b) => a.started_at - b.started_at || (a.id < b.id ? -1 : 1))
  const boats = h.moves.filter(m => here(m.made_at, m.left_at)).sort((a, b) => a.made_at - b.made_at || (a.id < b.id ? -1 : 1))
  const out: Ship[] = large.slice(0, ANCHORS.length).map((i, berth): Ship => {
    const left = i.left_at !== null && i.left_at <= now ? i.left_at : null
    const far = left !== null ? i.state === 'done' ? `Finished: ${i.kept} kept` : 'Stopped' : i.state === 'cleaning' ? 'Removing secrets before anything is saved' : i.past && i.state === 'reading' ? 'Being read' : i.past && i.waiting ? `${many(i.waiting, 'proposal')} found` : i.state === 'reading' ? `Reading part ${Math.min(i.read + 1, i.parts)} of ${i.parts}`
      : i.state === 'failed' ? 'It did not work' : i.waiting ? `${many(i.waiting, 'proposal')} to review` : 'Everything is reviewed'
    return { id: i.id, kind: 'import', berth, title: i.name, what: KINDS[i.kind] ?? 'A chat or notes', far, since: i.started_at, left,
      crates: left !== null ? [] : GROUPS.flatMap(([group, name]) => (i.groups[group] ? [{ group, name, many: i.groups[group]! }] : [])),
      next: i.state === 'review' ? i.waiting ? `Review ${many(i.waiting, 'proposal')}` : 'Finish this review' : i.state === 'failed' ? 'See what went wrong' : 'Open this import', agent: null, aboard: false }
  })
  for (const [berth, m] of boats.slice(0, BOATS.length).entries()) {
    const left = m.left_at !== null && m.left_at <= now ? m.left_at : null
    const far = left !== null ? 'Finished' : m.state === 'open' ? 'Waiting for the new chat' : m.state === 'running' ? m.round > 1 ? `Round ${m.round} of the quiz, ${m.score} of ${m.questions} right so far` : 'Reading the starter pack and answering the quiz'
      : m.passed ? `✓ Passed the quiz: ${m.score} of ${m.questions}` : `! Did not pass the quiz: ${m.score} of ${m.questions}`
    out.push({ id: m.id, kind: m.merge ? 'merge' : 'move', berth, title: m.goal || 'A chat', what: m.merge ? 'Two chats, merged for a new AI' : 'A chat, moving to a new AI', far, since: m.made_at, left, crates: [],
      next: m.state === 'done' ? m.passed ? 'Finish this move' : 'See what is missing' : 'Open this move', agent: m.agent_id,
      // on board until it passes, and only once the boat is here
      aboard: left === null && !!m.agent_id && !m.passed && now - m.made_at >= SAIL })
  }
  return { ships: out, more: Math.max(0, large.length - ANCHORS.length) + Math.max(0, boats.length - BOATS.length) }
}

// Where a ship is

export type Course = Point & { face: number }
export const mooring = (kind: Ship['kind'], berth: number) => (kind === 'import' ? ANCHORS : BOATS)[berth]
const turned = (from: number, to: number, t: number) => from + Math.atan2(Math.sin(to - from), Math.cos(to - from)) * t
/** On the way from the open sea to the mooring. 0 is far out, 1 is moored. */
export function on(kind: Ship['kind'], berth: number, t: number): Course {
  const m = mooring(kind, berth), [a, b] = [m.from, m.by], u = 1 - t
  const x = u * u * a.x + 2 * u * t * b.x + t * t * m.x, z = u * u * a.z + 2 * u * t * b.z + t * t * m.z
  const dx = 2 * u * (b.x - a.x) + 2 * t * (m.x - b.x), dz = 2 * u * (b.z - a.z) + 2 * t * (m.z - b.z)
  const last = Math.min(1, Math.max(0, (t - 0.8) / 0.2))
  return { x, z, face: turned(Math.atan2(dx, dz), m.face, last * last * (3 - 2 * last)) }
}
/** Where the ship is at this moment. With `still` it is simply there. */
export function course(ship: Pick<Ship, 'kind' | 'berth' | 'since' | 'left'>, now: number, still = false): Course {
  if (ship.left !== null) {
    const t = still ? 1 : Math.min(1, Math.max(0, (now - ship.left) / SAIL)), way = on(ship.kind, ship.berth, 1 - t * t)
    const m = mooring(ship.kind, ship.berth), round = Math.min(1, t / 0.45) // it turns around first
    return { ...way, face: turned(m.face, on(ship.kind, ship.berth, Math.min(0.79, 1 - t * t)).face + Math.PI, round * round * (3 - 2 * round)) }
  }
  const t = still ? 1 : Math.min(1, Math.max(0, (now - ship.since) / SAIL))
  return on(ship.kind, ship.berth, 1 - (1 - t) * (1 - t))
}
/** Where the crates stand on the dock. */
export const CRATES: Point[] = [0, 1, 2].map(i => ({ x: -28.6 - i * 1.25, z: DOCK.z - 0.95 }))
