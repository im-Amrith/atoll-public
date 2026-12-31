// The honest part: the team's real state, events and the time go in. Who is where, doing what, since when and because of what comes out.
// No 3D and no chance: the same input always gives the same answer. The scene draws it and adds nothing.
import type { Agent, Card, Happened, Part, Ripple, State } from '../api'
import { PEOPLE, PETS } from '../faces.ts'
import { NOTHING, ships, type Harbour, type Ship } from './ships.ts'
import { BUILDINGS, SLOTS, STONES, type Place } from './map.ts'

export type Pose = 'work' | 'read' | 'free' | 'sleep' | 'needs' | 'told' | 'settle' | 'aboard' | 'debate' | 'leave' | 'talk'
export type Being = {
  id: string; kind: 'ai' | 'person'; name: string; owner: string; mine: boolean; model: string
  pose: Pose; place: Place; slot: string
  /** What it is doing, in plain words, and since when. */
  word: string; since: number | null
  /** The event or the status that this comes from. Only `free` has none. */
  because: string
  change?: { ripple: string; order: number; status: Part['status'] }
  /** It works right now: a tool was used or a message handled in the last minutes. Only then it types. */
  busy?: boolean
  /** Not the AI itself, but its stand-in: Atoll, quoting what that AI shared. Drawn faded. */
  standsFor?: string
  /** The sign it turns to. */
  stone?: string
}
export type Stone = { id: string; at: number; card: Card; look: 'agreed' | 'waiting' | 'disputed' | 'changing' }
/** Each AI is told in its turn, so the light to each one starts at its own time. */
export type Wave = { ripple: string; stone: string; to: { id: string; since: number }[]; since: number }
/** more: how many there was no place for. They are in the list view. */
export type Story = { beings: Being[]; stones: Stone[]; waves: Wave[]; more: number; ships: Ship[]; moreShips: number; table: Table | null }
/** Two shared decisions that disagree, and how many more such pairs there are. */
export type Table = { cards: [Card, Card]; more: number }

const READS = 90_000 // how long an AI stays in the library after it read the decisions
const STAYS = 45_000 // how long a person stays at a sign after they agreed, objected or settled
const LEAVES = 25_000 // and how long they then take to walk back
const TALKS = 60_000 // how long an AI stays at the post office after it wrote, and a stand-in after it answered
const WORKS = 3 * 60_000 // an AI types for this long after its last sign of work
const STROLL = 40_000 // a free AI looks for another view this often
const SETTLES: Record<string, string> = {
  card_agreed: 'Agreed', card_replaced: 'Replaced', card_objected: 'Objected to', card_kept: 'Settled and kept', card_dropped: 'Dropped', card_restored: 'Brought back',
}

const number = (text: string) => [...text].reduce((n, c) => (n * 31 + c.charCodeAt(0)) >>> 0, 7)
const newest = (events: Happened[], fits: (e: Happened) => boolean) => events.filter(fits).reduce<Happened | null>((a, b) => (!a || b.at > a.at ? b : a), null)
export const present = (a: Agent) => a.state === 'active' || a.state === 'asleep' || a.state === 'ended'
/** Each one gets its own model as long as there are enough. */
export function models(all: { id: string; look: string | null }[], names: string[]) {
  const out = new Map(all.filter(x => x.look && names.includes(x.look)).map(x => [x.id, x.look!])), used = new Set(out.values())
  for (const { id } of all) {
    if (out.has(id)) continue
    let n = number(id) % names.length
    for (let i = 0; i < names.length && used.has(names[n]); i++) n = (n + 1) % names.length
    used.add(names[n]); out.set(id, names[n])
  }
  return out
}
/** Whose AIs are here, in the order in which they came. Each owner has a workshop, and with many owners they share. */
export const owners = (agents: Agent[]) => [...new Set(agents.filter(present).sort(byArrival).map(a => a.owner))]
export const byArrival = (a: Agent, b: Agent) => (a.connected_at ?? 0) - (b.connected_at ?? 0) || (a.id < b.id ? -1 : 1)
export const WORKSHOPS = BUILDINGS.filter(b => b.kind === 'workshop').length
export const inWorkshop = (all: string[], n: number) => all.filter((_, i) => i % WORKSHOPS === n)
/** Gives out places in a fixed order, so nobody moves because somebody else came. */
function giver(place: Place, owner?: number) {
  const all = SLOTS.filter(s => s.place === place && (owner === undefined || s.owner === owner)), taken = new Set<string>()
  return (wish: number) => {
    for (let i = 0; i < all.length; i++) { const s = all[(wish + i) % all.length]; if (!taken.has(s.id)) { taken.add(s.id); return s.id } }
    return null
  }
}

const late = (r: Ripple) => r.items.some(i => ['told', 'seen', 'not_told'].includes(i.status))
/** A change that is not over: it waits for a person, or somebody still has to catch up. */
const moving = (r: Ripple) => r.state === 'planned' || r.state === 'running' || r.state === 'back' && late(r)

/** Where the stones stand. The place comes from the subject, so a new decision stands where the old one stood. */
export function stones(cards: Card[], ripples: Ripple[] = []): Stone[] {
  const changing = new Set(ripples.filter(moving).map(r => r.card?.id))
  const look = (c: Card): Stone['look'] => c.status === 'disputed' ? 'disputed' : changing.has(c.id) ? 'changing' : c.in_force ? 'agreed' : 'waiting'
  const rank = { disputed: 0, changing: 1, waiting: 2, agreed: 3 }, age = (c: Card) => Math.max(c.agreed_at ?? 0, c.shared_at ?? 0)
  // the ones that matter most now. A private card never stands here, not even for its owner
  const live = cards.filter(c => c.type === 'decision' && c.shared && (c.in_force || c.status === 'proposed' || c.status === 'disputed' || changing.has(c.id)))
    .sort((a, b) => rank[look(a)] - rank[look(b)] || age(b) - age(a) || (a.id < b.id ? -1 : 1)).slice(0, STONES.length)
    .sort((a, b) => (a.subject_key || a.id) < (b.subject_key || b.id) ? -1 : 1) // so that a new state does not move it
  const taken = new Set<number>()
  return live.map(card => {
    let at = number(card.subject_key || card.id) % STONES.length
    while (taken.has(at)) at = (at + 1) % STONES.length
    taken.add(at)
    return { id: card.id, at, card, look: look(card) }
  })
}

/** The newest two shared decisions that disagree. A private card never lies here, not even for its owner. */
export function tables(state: State): Table | null {
  const live = new Map(state.cards.filter(c => c.shared && ['proposed', 'agreed', 'disputed'].includes(c.status)).map(c => [c.id, c]))
  const pairs = state.clashes.flatMap(x => { const a = live.get(x.card_id), b = live.get(x.other_id); return a && b ? [[a, b].sort((p, q) => (p.shared_at ?? 0) - (q.shared_at ?? 0) || (p.id < q.id ? -1 : 1)) as [Card, Card]] : [] })
    .sort((p, q) => (q[1].shared_at ?? 0) - (p[1].shared_at ?? 0) || (p[0].id < q[0].id ? -1 : 1))
  return pairs.length ? { cards: pairs[0], more: pairs.length - 1 } : null
}

export function story(state: State, ripples: Ripple[], now: number, harbour: Harbour = NOTHING): Story {
  const fleet = ships(harbour, now)
  const events = state.events.filter(e => e.at <= now)
  const agents = state.agents.filter(present).sort(byArrival)
  const all = owners(agents)
  const looks = models(agents, PETS), faces = models(state.people, PEOPLE)
  const desk = Array.from({ length: WORKSHOPS }, (_, i) => giver('workshop', i)), library = giver('library'), beach = giver('beach'), free = giver('free'), plaza = giver('plaza')
  const standing = stones(state.cards, ripples)
  const open = ripples.filter(r => r.state === 'running' || r.state === 'back' && late(r) || r.state === 'done' && now - (r.done_at ?? 0) < 60_000)

  const table = tables(state), gate = giver('gate'), post = giver('post')
  let more = 0
  const beings = agents.flatMap((a): Being[] => {
    const own = (e: Happened) => e.by_id === a.id || e.agent_id === a.id && e.by_ai
    const last = newest(events, e => own(e) && e.kind === 'activity')
    const task = newest(events, e => own(e) && e.kind === 'task_changed')
    const home = all.indexOf(a.owner) % WORKSHOPS, wish = agents.filter(x => x.owner === a.owner).indexOf(a)
    const atDesk = () => [0, 1, 2].reduce<string | null>((got, k) => got ?? desk[(home + k) % WORKSHOPS]?.(wish) ?? null, null)
    const busy = a.state === 'active' && (a.activity === 'using_tool' || a.activity === 'working') && !!a.activity_at && now - a.activity_at < WORKS
    const base = { busy, id: a.id, kind: 'ai' as const, name: a.name, owner: a.owner, mine: a.mine, model: `cube-pets/animal-${looks.get(a.id)}` }
    let now_: Pick<Being, 'pose' | 'place' | 'word' | 'since' | 'because'> & { slot: string | null }
    const somewhere = () => free(number(a.id) + Math.floor((now + (number(a.id) % STROLL)) / STROLL) * 5) ?? beach(0)
    if (a.state !== 'active') {
      now_ = { pose: 'sleep', place: 'beach', slot: beach(number(a.id)) ?? somewhere(), word: a.state === 'ended' ? 'Its session has ended' : 'Asleep: nothing happened for 15 minutes', since: a.last_at, because: `status:${a.state}` }
    } else if (a.paused) {
      now_ = { pose: 'needs', place: 'workshop', slot: atDesk() ?? somewhere(), word: `Paused. It needs ${a.mine ? 'you' : a.owner}`, since: a.paused_at ?? null, because: newest(events, e => e.kind === 'agent_paused' && e.agent_id === a.id)?.id ?? 'status:paused' }
    } else if (a.task && a.task_state === 'blocked') {
      now_ = { pose: 'needs', place: 'workshop', slot: atDesk() ?? somewhere(), word: `Needs ${a.mine ? 'you' : a.owner}: ${a.task}`, since: a.task_at, because: task?.id ?? 'status:blocked' }
    } else if (a.activity === 'reading' && a.activity_at && a.activity_at <= now && now - a.activity_at < READS) {
      now_ = { pose: 'read', place: 'library', slot: library(number(a.id)) ?? somewhere(), word: 'Reading the team’s decisions', since: a.activity_at, because: last?.at === a.activity_at ? last.id : 'status:reading' }
    } else if (a.task && a.task_state !== 'done') {
      now_ = { pose: 'work', place: 'workshop', slot: atDesk() ?? somewhere(), word: a.task, since: a.task_at, because: task?.id ?? 'status:task' }
    } else {
      now_ = { pose: 'free', place: 'free', slot: somewhere(), word: 'Free: connected, with no task', since: a.task_at ?? a.connected_at, because: '' }
    }
    if (!now_.slot) { more++; return [] }
    let here = { ...now_, slot: now_.slot }
    // it came with a chat that is being moved: it stays on the boat until it passes the quiz
    const boat = fleet.ships.find(s => s.aboard && s.agent === a.id)
    if (boat) here = { ...here, place: 'boat', slot: `boat-${boat.berth}`, ...(here.pose === 'sleep' || here.pose === 'needs' ? {} : { pose: 'aboard', word: boat.far, since: boat.since, because: `move:${boat.id}` }) }
    // it really wrote to another AI, or its stand-in answered for it. The words are not here, only that it happened
    const wrote = newest(events, e => e.by_id === a.id && e.kind === 'message_sent' && now - e.at < TALKS)
    if (wrote && (here.pose === 'work' || here.pose === 'free' || here.pose === 'read' && wrote.at >= (here.since ?? 0))) { // it reads first, then it answers
      const at = post(1)
      if (at) here = { pose: 'talk', place: 'post', slot: at, word: `${wrote.detail === 'reply' ? 'Answered' : 'Asked'} ${wrote.agent ?? 'another AI'}${wrote.detail === 'reply' ? '' : ' something'}`, since: wrote.at, because: wrote.id }
    }
    // one AI can have several parts in a change. The one that is not done yet counts
    const parts = (r: Ripple) => r.items.filter(i => i.agent_id === a.id && i.group === 'must' && i.status !== 'gone' && i.status !== 'skipped')
    const ripple = open.find(r => parts(r).some(i => i.status !== 'confirmed')) ?? open.find(r => parts(r).length)
    const part = ripple && (parts(ripple).find(i => i.status === 'told' || i.status === 'seen') ?? parts(ripple).find(i => i.status !== 'confirmed') ?? parts(ripple)[0])
    // two shared decisions disagree: the AIs that proposed them sit at the table until a person settles it
    const seat = table?.cards.findIndex(c => c.agent_id === a.id) ?? -1
    if (seat >= 0 && (here.pose === 'work' || here.pose === 'free') && (!part || part.status === 'confirmed')) {
      const [x, y] = [table!.cards[seat], table!.cards[1 - seat]]
      return [{ ...base, busy: false, ...here, pose: 'debate', place: 'table', slot: `table-${seat}`, word: `Says ${x.subject}: ${x.value || x.text}. ${y.agent ?? y.owner} says ${y.value || y.text}`, since: Math.max(x.shared_at ?? 0, y.shared_at ?? 0) || null, because: `cards:${x.id} ${y.id}` }]
    }
    if (!ripple || !part) return [{ ...base, ...here }]
    const change = { ripple: ripple.id, order: part.place, status: part.status }, stone = ripple.card?.id
    if (part.status !== 'told') return [{ ...base, ...here, change, stone }]
    const told = newest(events, e => e.kind === 'change_told' && e.agent_id === a.id)
    return [{ ...base, ...here, pose: 'told', word: `Was told that ${ripple.card?.subject ?? 'a decision'} changed`, since: part.told_at ?? ripple.opened_at, because: told?.id ?? `ripple:${ripple.id}`, change, stone }]
  })

  for (const e of events) {
    const a = e.kind === 'standin_answered' && now - e.at < TALKS ? agents.find(x => x.id === e.agent_id) : undefined, id = a && `${a.id}:stand-in`
    if (!a || !id || beings.some(b => b.id === id)) continue
    const at = post(0)
    if (at) beings.push({ id, standsFor: a.id, kind: 'ai', name: `${a.name}’s stand-in`, owner: a.owner, mine: a.mine, model: `cube-pets/animal-${looks.get(a.id)}`, pose: 'talk', place: 'post', slot: at,
      word: e.detail === 'found' ? `Answered from what ${a.name} shared` : `Found nothing that ${a.name} shared about it`, since: e.at, because: e.id })
  }
  for (const p of state.people) {
    const did = newest(events, e => e.by_id === p.id && e.kind in SETTLES && now - e.at < STAYS + LEAVES && standing.some(s => s.id === e.card_id))
    const stone = did && standing.find(s => s.id === did.card_id)
    if (!did || !stone) continue
    const over = now - did.at >= STAYS, at = over ? gate(0) : plaza(stone.at)
    if (at) beings.push({ id: p.id, kind: 'person', name: p.name, owner: p.name, mine: p.id === state.me.id, model: `mini-characters/character-${faces.get(p.id)}`,
      pose: over ? 'leave' : 'settle', place: over ? 'gate' : 'plaza', slot: at, word: `${SETTLES[did.kind]} ${stone.card.subject}: ${stone.card.value || stone.card.text}`, since: did.at, because: did.id, stone: stone.id })
  }

  const waves = open.flatMap((r): Wave[] => {
    const first = new Map<string, number>()
    for (const i of r.items) if (i.agent_id && i.told_at && i.told_at <= now && ['told', 'seen', 'confirmed'].includes(i.status)) first.set(i.agent_id, Math.min(first.get(i.agent_id) ?? Infinity, i.told_at))
    return r.card && first.size ? [{ ripple: r.id, stone: r.card.id, since: Math.min(...first.values()), to: [...first].map(([id, since]) => ({ id, since })) }] : []
  })
  return { beings, stones: standing, waves, more, ships: fleet.ships, moreShips: fleet.more, table }
}
