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
  state: 'never' | 'active' | 'asleep' | 'ended' | 'stopped'; activity: string | null; last_at: number | null
  task: string | null; task_state: string | null; may_share: boolean | null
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

async function read<T>(request: Promise<Response>): Promise<T> {
  let response: Response
  try {
    response = await request
  } catch {
    throw new Refused(0, 'offline', 'Atoll is not answering. Check that it is running, then try again.')
  }
  const body = await response.json().catch(() => null)
  if (!response.ok || body === null) {
    throw new Refused(response.status, body?.code ?? 'broken',
      body?.message ?? 'Something went wrong in Atoll. Try again.', body?.card)
  }
  return body as T
}

export const get = <T,>(path: string) => read<T>(fetch(path))
export const post = <T,>(path: string, body: object = {}, key = newKey()) => read<T>(fetch(path, {
  method: 'POST', body: JSON.stringify(body),
  headers: { 'Content-Type': 'application/json', 'Idempotency-Key': key },
}))

/** The address other programs should use. On Windows the name is 2 seconds slower for each request than the number. */
export const address = () => location.origin.replace('//localhost', '//127.0.0.1')
