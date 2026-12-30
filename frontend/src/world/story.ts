// The honest part: the team's real state, events and the time go in. Who is where, doing what, since when and because of what comes out.
// No 3D and no chance: the same input always gives the same answer. The scene draws it and adds nothing.
import type { Agent, Card, Happened, Part, Ripple, State } from '../api'
import { SLOTS, STONES, type Place } from './map.ts'

export type Pose = 'work' | 'read' | 'free' | 'sleep' | 'needs' | 'told' | 'settle'
export type Being = {
  id: string; kind: 'ai' | 'person'; name: string; owner: string; mine: boolean; model: string
  pose: Pose; place: Place; slot: string
  /** What it is doing, in plain words, and since when. */
  word: string; since: number | null
  /** The event or the status that this comes from. Only `free` has none. */
  because: string
  change?: { ripple: string; order: number; status: Part['status'] }
  /** The stone it turns to. */
  stone?: string
}
export type Stone = { id: string; at: number; card: Card; look: 'agreed' | 'waiting' | 'disputed' }
export type Wave = { ripple: string; stone: string; to: string[]; since: number }
/** more: how many there was no place for. They are in the list view. */
export type Story = { beings: Being[]; stones: Stone[]; waves: Wave[]; more: number }

export const PETS = 'fox cat panda penguin bunny koala beaver parrot tiger deer pig lion monkey polar raccoon mouse'.split(' ')
export const PEOPLE = 'female-a male-a female-b male-b female-c male-c female-d male-d female-e male-e female-f male-f'.split(' ')
const READS = 90_000 // how long an AI stays in the library after it read the decisions
const STAYS = 45_000 // how long a person stays at a stone after they agreed, objected or settled
const STROLL = 40_000 // a free AI looks for another view this often
const SETTLES: Record<string, string> = {
  card_agreed: 'Agreed', card_replaced: 'Replaced', card_objected: 'Objected to', card_kept: 'Settled and kept', card_dropped: 'Dropped', card_restored: 'Brought back',
}

const number = (text: string) => [...text].reduce((n, c) => (n * 31 + c.charCodeAt(0)) >>> 0, 7)
const newest = (events: Happened[], fits: (e: Happened) => boolean) => events.filter(fits).reduce<Happened | null>((a, b) => (!a || b.at > a.at ? b : a), null)
const present = (a: Agent) => a.state === 'active' || a.state === 'asleep' || a.state === 'ended'
/** Each one gets its own model as long as there are enough. */
function models(ids: string[], names: string[]) {
  const out = new Map<string, string>(), used = new Set<string>()
  for (const id of ids) {
    let n = number(id) % names.length
    for (let i = 0; i < names.length && used.has(names[n]); i++) n = (n + 1) % names.length
    used.add(names[n]); out.set(id, names[n])
  }
  return out
}
/** Gives out places in a fixed order, so nobody moves because somebody else came. */
function giver(place: Place, owner?: number) {
  const all = SLOTS.filter(s => s.place === place && (owner === undefined || s.owner === owner)), taken = new Set<string>()
  return (wish: number) => {
    for (let i = 0; i < all.length; i++) { const s = all[(wish + i) % all.length]; if (!taken.has(s.id)) { taken.add(s.id); return s.id } }
    return null
  }
}

/** Where the stones stand. The place comes from the subject, so a new decision stands where the old one stood. */
export function stones(cards: Card[]): Stone[] {
  const live = cards.filter(c => c.type === 'decision' && (c.in_force || c.status === 'proposed' || c.status === 'disputed'))
    .sort((a, b) => Number(b.in_force) - Number(a.in_force) || (b.shared_at ?? 0) - (a.shared_at ?? 0)).slice(0, STONES.length)
  const taken = new Set<number>()
  return live.map(card => {
    let at = number(card.subject_key || card.id) % STONES.length
    while (taken.has(at)) at = (at + 1) % STONES.length
    taken.add(at)
    return { id: card.id, at, card, look: card.status === 'disputed' ? 'disputed' : card.in_force ? 'agreed' : 'waiting' }
  })
}

export function story(state: State, ripples: Ripple[], now: number, chosen: Record<string, string> = {}): Story {
  const events = state.events.filter(e => e.at <= now)
  const agents = state.agents.filter(present).sort((a, b) => (a.connected_at ?? 0) - (b.connected_at ?? 0) || (a.id < b.id ? -1 : 1))
  const owners = [...new Set(agents.map(a => a.owner))]
  const looks = models(agents.map(a => a.id), PETS), faces = models(state.people.map(p => p.id), PEOPLE)
  const desk = owners.map((_, i) => giver('workshop', i)), library = giver('library'), beach = giver('beach'), free = giver('free'), plaza = giver('plaza')
  const standing = stones(state.cards)
  const open = ripples.filter(r => r.state === 'running' || r.state === 'done' && now - (r.done_at ?? 0) < 60_000)

  let more = 0
  const beings = agents.flatMap((a): Being[] => {
    const own = (e: Happened) => e.agent === a.name && e.by_ai || e.by === a.name
    const last = newest(events, e => own(e) && e.kind === 'activity')
    const task = newest(events, e => own(e) && e.kind === 'task_changed')
    const mine = giver('workshop', owners.indexOf(a.owner)) && desk[owners.indexOf(a.owner)](agents.filter(x => x.owner === a.owner).indexOf(a))
    const base = { id: a.id, kind: 'ai' as const, name: a.name, owner: a.owner, mine: a.mine, model: `cube-pets/animal-${chosen[a.id] ?? looks.get(a.id)}` }
    let now_: Pick<Being, 'pose' | 'place' | 'word' | 'since' | 'because'> & { slot: string | null }
    const somewhere = () => free(number(a.id) + Math.floor((now + (number(a.id) % STROLL)) / STROLL) * 5) ?? beach(0)
    if (a.state !== 'active') {
      now_ = { pose: 'sleep', place: 'beach', slot: beach(number(a.id)) ?? somewhere(), word: a.state === 'ended' ? 'Its session has ended' : 'Asleep: nothing happened for 15 minutes', since: a.last_at, because: `status:${a.state}` }
    } else if (a.task && a.task_state === 'blocked') {
      now_ = { pose: 'needs', place: 'workshop', slot: mine ?? somewhere(), word: `Needs ${a.mine ? 'you' : a.owner}: ${a.task}`, since: task?.at ?? a.last_at, because: task?.id ?? 'status:blocked' }
    } else if (last?.detail === 'reading' && now - last.at < READS) {
      now_ = { pose: 'read', place: 'library', slot: library(number(a.id)) ?? mine ?? somewhere(), word: 'Reading the team’s decisions', since: last.at, because: last.id }
    } else if (a.task && a.task_state !== 'done' && mine) {
      now_ = { pose: 'work', place: 'workshop', slot: mine, word: a.task, since: task?.at ?? a.last_at, because: task?.id ?? 'status:task' }
    } else {
      now_ = { pose: 'free', place: 'free', slot: somewhere(), word: 'Free: connected, with no task', since: task?.at ?? a.connected_at, because: '' }
    }
    if (!now_.slot) { more++; return [] }
    const here = { ...now_, slot: now_.slot }
    const ripple = open.find(r => r.items.some(i => i.agent_id === a.id && i.status !== 'gone' && i.status !== 'skipped'))
    const part = ripple?.items.find(i => i.agent_id === a.id && i.status !== 'gone' && i.status !== 'skipped')
    if (!ripple || !part) return [{ ...base, ...here }]
    const change = { ripple: ripple.id, order: part.place, status: part.status }, stone = ripple.card?.id
    if (part.status !== 'told') return [{ ...base, ...here, change, stone }]
    const told = newest(events, e => e.kind === 'change_told' && e.agent === a.name)
    return [{ ...base, ...here, pose: 'told', word: `Was told that ${ripple.card?.subject ?? 'a decision'} changed`, since: told?.at ?? ripple.opened_at, because: told?.id ?? `ripple:${ripple.id}`, change, stone }]
  })

  for (const p of state.people) {
    const did = newest(events, e => e.by === p.name && !e.by_ai && e.kind in SETTLES && now - e.at < STAYS)
    const stone = did && standing.find(s => s.id === did.card_id)
    if (!did || !stone) continue
    const at = plaza(stone.at)
    if (at) beings.push({ id: p.id, kind: 'person', name: p.name, owner: p.name, mine: p.id === state.me.id, model: `mini-characters/character-${chosen[p.id] ?? faces.get(p.id)}`,
      pose: 'settle', place: 'plaza', slot: at, word: `${SETTLES[did.kind]} ${stone.card.subject}: ${stone.card.value || stone.card.text}`, since: did.at, because: did.id, stone: stone.id })
  }

  const waves = open.flatMap((r): Wave[] => {
    const told = events.filter(e => e.kind === 'change_told' && r.items.some(i => i.agent === e.agent) && e.at >= r.opened_at)
    return r.card && told.length ? [{ ripple: r.id, stone: r.card.id, since: Math.min(...told.map(e => e.at)), to: r.items.filter(i => i.agent_id && told.some(e => e.agent === i.agent)).map(i => i.agent_id!) }] : []
  })
  return { beings, stones: standing, waves, more }
}
