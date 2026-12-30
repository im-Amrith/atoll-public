// The past, for the slider. The server sends steps, and only those that this viewer was allowed to see at their time.
// This picks the last step of each thing at the slider's time. It adds nothing.
import type { Agent, Card, Happened, Part, Ripple, State } from '../api'
import type { Harbour } from './ships.ts'

type Steps = Record<string, [number, Record<string, unknown>][]>
export type Past = Record<'cards' | 'agents' | 'people' | 'links' | 'clashes' | 'ripples' | 'parts' | 'imports' | 'moves', Steps> & { from: number; to: number; events: Happened[] }
export type Moment = { state: State; ripples: Ripple[]; harbour: Harbour }

const ASLEEP = 15 * 60_000 // the same as on the server

function pick<T extends object>(all: Steps, at: number): T[] {
  return Object.values(all).flatMap(steps => {
    const now = Object.assign({}, ...steps.filter(([when]) => when <= at).map(([, what]) => what))
    return Object.keys(now).length && !now.gone ? [now as T] : []
  })
}

export function moment(past: Past, live: State, at: number): Moment {
  const cards = pick<Card>(past.cards, at), by = new Map(cards.map(c => [c.id, c]))
  const links = pick<{ from: string; to: string }>(past.links, at)
  const ends = (id: string | null, from: 'from' | 'to') => links.filter(l => l[from] === id).flatMap(l => by.get(l[from === 'from' ? 'to' : 'from']) ?? [])
  const agents = pick<Agent & { stopped: boolean; work: string | null }>(past.agents, at).map(a => ({
    ...a, relies_on: ends(a.work, 'from'),
    state: a.stopped ? 'stopped' as const : a.last_at === null ? 'never' as const : at - a.last_at > ASLEEP ? 'asleep' as const : a.activity === 'ended' ? 'ended' as const : 'active' as const,
  }))
  const parts = pick<Part & { ripple: string }>(past.parts, at), open = (r: Ripple) => (r.state === 'done' ? 1 : 0)
  return {
    state: {
      ...live, now: at, agents, people: pick(past.people, at), events: past.events.filter(e => e.at <= at), cards_total: cards.length,
      cards: cards.map((c): Card => ({ ...c, relies_on: ends(c.id, 'from'), relied_on_by: ends(c.id, 'to') })),
      clashes: pick<State['clashes'][0]>(past.clashes, at).filter(x => by.has(x.card_id) && by.has(x.other_id)),
    },
    ripples: pick<Ripple>(past.ripples, at).map(r => ({ ...r, items: r.state === 'planned' ? [] : parts.filter(p => p.ripple === r.id).sort((a, b) => a.place - b.place) }))
      .sort((a, b) => open(a) - open(b) || b.opened_at - a.opened_at),
    harbour: { imports: pick(past.imports, at), moves: pick(past.moves, at) },
  }
}

const NEAR = 3_000
/** When something happened, in order. Playing skips the quiet time between two of them. */
export const beats = (past: Past) => [...new Set([...past.events.map(e => e.at), ...Object.values(past.agents).flatMap(steps => steps.map(([at]) => at))])].filter(at => at > past.from).sort((a, b) => a - b)
/** Where the clock goes after a little time of playing. After each event everybody gets time to walk before a quiet stretch is skipped. */
export function onward(beats: number[], at: number, by: number, end: number, rest = 40_000) {
  const next = at + by, last = beats.findLast(b => b <= at) ?? -Infinity, coming = beats.find(b => b > at)
  if (next - last < rest) return Math.min(next, end)
  return Math.min(end, coming === undefined ? end : Math.max(next, coming - NEAR))
}
