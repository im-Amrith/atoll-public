export type Brief = {
  id: string; version: string; type: string; subject: string; value: string; text: string; proof: string
  owner: string; status: string; in_force: boolean; shared: boolean
}
export type Card = Brief & {
  subject_key: string; reason: string; source: string; mine: boolean; agent: string | null
  agreed_by: string | null; agreed_at: number | null; created_at: number | null; shared_at: number | null
  can_settle: boolean; settler: string
  objections: { by: string; reason: string; at: number }[]
  clashes: { other: Brief }[]; would_replace: Brief[]; relies_on: Brief[]; relied_on_by: Brief[]
}
export type Agent = {
  id: string; name: string; tool: string; owner: string; mine: boolean
  state: 'never' | 'active' | 'asleep' | 'ended' | 'stopped'; activity: string | null; last_at: number | null; connected_at: number | null
  task: string | null; task_state: string | null; may_share: boolean | null
  reconnect: boolean
}
export type Happened = {
  id: string; kind: string; at: number; by: string; by_ai: boolean; card_id: string | null; subject: string | null
  person: string | null; agent: string | null; detail: string | null; private: boolean
}
export type State = {
  now: number; team: { id: string; name: string }
  me: { id: string; name: string; owner: boolean; has_pin: boolean; pin_fresh: boolean }
  people: { id: string; name: string; owner: boolean; left: boolean }[]
  agents: Agent[]; cards: Card[]; cards_total: number
  clashes: { card_id: string; other_id: string }[]; events: Happened[]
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
  const slow = setTimeout(() => waking(me, true), SLOW)
  try {
    for (;;) {
      const response = await send().catch(() => null)
      if (response && !asleep(response)) return response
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

/** The address other programs should use. On Windows the name is 2 seconds slower for each request than the number. */
export const address = () => location.origin.replace('//localhost', '//127.0.0.1')
