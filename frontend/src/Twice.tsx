import type { State } from './api'

/** Two AIs seem to do the same work. Either owner can say that it is not so. */
export function Twice({ agent, state, act, done }: { agent: string; state: State; act?: (path: string) => Promise<unknown>; done?: () => unknown }) {
  return <>{state.same_work?.filter(x => x.works.some(w => w.agent_id === agent)).map(x => {
    const other = x.works.find(w => w.agent_id !== agent)
    return other && <div key={x.id} className="twice"><p><b>⧉ Same work?</b> {other.agent}, {other.owner}’s AI, works on “{other.task}”.</p>
      {act && x.may_close && <button className="second" onClick={() => void act(`/api/same-work/${x.id}/close`).then(() => done?.(), () => done?.())}>Not the same work</button>}</div>
  })}</>
}
