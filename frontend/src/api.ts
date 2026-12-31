export type Brief = {
  id: string; version: string; type: string; subject: string; value: string; text: string; proof: string
  owner: string; status: string; in_force: boolean; shared: boolean
}
export type Card = Brief & {
  subject_key: string; reason: string; source: string; mine: boolean; agent: string | null; agent_id: string | null
  agreed_by: string | null; agreed_at: number | null; created_at: number | null; shared_at: number | null
  can_settle: boolean; settler: string
  /** Only in replay: its words were changed after this moment. */
  reworded?: boolean
  objections: { by: string; reason: string; at: number }[]
  clashes: { other: Brief }[]; would_replace: Brief[]; relies_on: Brief[]; may_rely_on: Brief[]; relied_on_by: Brief[]
}
export type Agent = {
  /** What its task relies on, as far as this viewer may know. Only what was stated, never a guess. */
  relies_on: { id: string; subject: string; value: string; status: string; in_force: boolean }[]
  activity_at: number | null; task_at: number | null
  id: string; name: string; tool: string; owner: string; mine: boolean
  state: 'never' | 'active' | 'asleep' | 'ended' | 'stopped'; activity: string | null; last_at: number | null; connected_at: number | null
  task: string | null; task_state: string | null; may_share: boolean | null
  reconnect: boolean
  /** The character that its owner chose, if any. */
  look: string | null
  /** Paused by a limit that its owner set. Why, the goal and the budget are only for the owner. */
  paused?: boolean; paused_at?: number | null; paused_why?: string | null; goal?: string | null; budget?: number | null
}
export type Happened = {
  id: string; kind: string; at: number; by: string; by_ai: boolean; card_id: string | null; subject: string | null
  other: string | null; person: string | null; agent: string | null; detail: string | null; private: boolean
  /** Who did it and which AI it is about. Two of them can have the same name. */
  by_id: string; agent_id: string | null
}
export type State = {
  now: number; team: { id: string; name: string }
  me: { id: string; name: string; owner: boolean; has_pin: boolean; pin_fresh: boolean }
  people: { id: string; name: string; owner: boolean; left: boolean; look: string | null }[]
  agents: Agent[]; cards: Card[]; cards_total: number
  clashes: { card_id: string; other_id: string }[]; events: Happened[]; same_work?: SameWork[]; reopened?: Reopened[]
  helper: { company: string; on: boolean; private: boolean } | null
  /** Only in a demo copy: when it ends, and how many calls of the hosted model it has left. */
  demo?: { until: number; calls: number; left: number; day_over: boolean; /** Why no real AI agent can work now. Empty if they can. */ crew_off: string; /** The AIs that the visitor connected. */ own: string[] } | null
}

export class Refused extends Error {
  constructor(public status: number, public code: string, message: string, public card?: Card) {
    super(message)
  }
}

/** One key for one click, so a request that is sent twice acts once. */
export const newKey = () => Array.from(crypto.getRandomValues(new Uint8Array(12)), b => b.toString(16).padStart(2, '0')).join('')

// A free server sleeps. While it wakes, requests get no answer, or one from the host instead of from Atoll.
const SLOW = 4_000 // say that it is waking after this long
const RETRY = 3_000
const GIVE_UP = 150_000

let answered = 0 // when Atoll itself last answered
/** Slow, but awake: it answered in the last minutes, and the host did not say since then that it is away. */
export const justAnswered = () => Date.now() - answered < 180_000
const waitingNow = new Set<object>()
let onWaking: (waking: boolean) => void = () => {}
/** Tells the page when Atoll is not answering yet, and when it is back. */
export const whenWaking = (listener: (waking: boolean) => void) => { onWaking = listener; listener(waitingNow.size > 0) }
const waking = (request: object, yes: boolean) => {
  if (yes) waitingNow.add(request)
  else waitingNow.delete(request)
  onWaking(waitingNow.size > 0)
}

const asleep = (response: Response) => [502, 503, 504].includes(response.status)
const pause = (ms: number) => new Promise(resolve => setTimeout(resolve, ms))

/** Sends a request, and sends the same one again until Atoll is awake. Its key stops it from acting twice. */
async function patiently(send: () => Promise<Response>): Promise<Response> {
  const me = {}, start = Date.now()
  const slow = setTimeout(() => waking(me, true), justAnswered() ? 2 * SLOW : SLOW)
  try {
    for (;;) {
      const response = await send().catch(() => null)
      if (response && !asleep(response)) { answered = Date.now(); return response }
      answered = 0
      if (Date.now() - start > GIVE_UP) {
        throw new Refused(0, 'offline', 'Atoll did not answer for more than two minutes. Check your internet connection, then try again.')
      }
      waking(me, true)
      await pause(RETRY)
    }
  } finally {
    clearTimeout(slow)
    waking(me, false)
  }
}

async function read<T>(send: () => Promise<Response>): Promise<T> {
  const response = await patiently(send)
  const body = await response.json().catch(() => null)
  if (!response.ok || body === null) {
    throw new Refused(response.status, body?.code ?? 'broken',
      body?.message ?? 'Something went wrong in Atoll. Try again.', body?.card)
  }
  return body as T
}

export const get = <T,>(path: string) => read<T>(() => fetch(path))
export const post = <T,>(path: string, body: object = {}, key = newKey()) => read<T>(() => fetch(path, {
  method: 'POST', body: JSON.stringify(body),
  headers: { 'Content-Type': 'application/json', 'Idempotency-Key': key },
}))

export const upload = <T,>(path: string, file: File) => read<T>(() => fetch(path, {
  method: 'POST', body: file, headers: { 'Content-Type': 'application/octet-stream', 'X-File-Name': encodeURIComponent(file.name).slice(0, 900) },
}))
export const zone = () => Intl.DateTimeFormat().resolvedOptions().timeZone || ''

export type Answer = { sure: 'recorded' | 'unsure' | 'nothing'; say: string; cards: Card[]; time: string | null; names: string[]; helped: string }
type End = { id: string; subject: string; value: string; owner: string; shared: boolean; in_force: boolean; status: string }
export type Subjects = {
  suggested: { a: End; b: End }[]
  made: { id: string; same: boolean; by: string; at: number; only_you: boolean; a: End; b: End }[]
}
export type Doubts = {
  disagree: { a: End; b: End }[]
  links: { id: string; name: string; agent: string | null; mine: boolean; to: { id: string; subject: string; value: string } }[]
}
export type Part = {
  id: string; part: string | null; name: string; type: string; group: 'must' | 'check'; why: string; because: string; place: number; step: number; after: string[]
  circle: boolean; agent: string | null; agent_id: string | null; person: string; only_you: boolean; mine: boolean; note: string; can_confirm: boolean; told_at: number | null
  status: 'planned' | 'not_told' | 'told' | 'seen' | 'confirmed' | 'on_hold' | 'skipped' | 'gone'
}
export type Touches = { items: Part[]; untouched: number; changes: boolean }
type Short = { id: string; subject: string; value: string; text: string; in_force: boolean }
export type Ripple = {
  id: string; kind: 'replaced' | 'dropped'; state: 'planned' | 'running' | 'back' | 'done'; paused: boolean; by: string; opened_at: number
  done_at: number | null; card: Short | null; before: Short[]; items: Part[]; untouched: number; seen: string; may_run: boolean
}
export type ToMove = { goal: string; next_step: string; cards: string[]; summary: string; chat?: string }
export type Week = { from: number; to: number; back: number; decided: Card[]; changed: Card[]; open: Card[] }
export type Leaving = { person: { id: string; name: string }; total: number; cards: { card: Card; missing: string[] }[] }
export type Import = {
  id: string; kind: string; name: string; state: 'cleaning' | 'reading' | 'review' | 'done' | 'stopped' | 'failed'; parts: number; read: number
  problem: string; waiting: number; kept: number; used_model: string; keep_text: boolean; created_at: number; delete_at: number | null; finished_at: number | null
}
export type Find = {
  id: string; type: string; subject: string; value: string; text: string; reason: string; proof: string; source: string
  state: 'waiting' | 'kept' | 'skipped'; maybe: boolean; before: string; after: string; hidden: Record<string, string>
}

/** The address other programs should use. On Windows the name is 2 seconds slower for each request than the number. */
export const address = () => location.origin.replace('//localhost', '//127.0.0.1')
export type SameWork = { id: string; at: number; may_close: boolean; works: { agent_id: string; agent: string; owner: string; task: string }[] }
/** A decision that stays in force although a fact behind it changed. */
export type Reopened = { card_id: string; fact_id: string; since: number; how: 'dropped' | 'deleted' | 'against'; fact: string; now: string | null }
