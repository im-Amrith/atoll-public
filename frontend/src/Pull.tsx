import { useState } from 'react'
import { message, useFresh } from './Ask'
import { when } from './Board'

type Found = { path: string; line: number; card_id: string; subject: string; value: string; text: string; shared: boolean; closest: boolean; in_force: boolean }
type Review = { id: string; repository: string; number: number; address: string; mine: boolean; by: string; at: number; shared: boolean; lines: number; cards: number | null; helped: string; notes: string[]; found: Found[] }
type Act = <T>(path: string, body?: object) => Promise<T>
const where = (f: Found) => f.path ? `${f.path}, line ${f.line}` : 'Title or description'
/** Only what the whole team may read. A private card never gets into a public comment. */
const comment = (r: Review) => ['This change seems to go against what our team decided:', '', ...r.found.filter(f => f.shared && !f.closest).map(f => `- \`${where(f)}\`: ${f.subject}: ${f.value || f.text}`), '',
  'Please change it, or ask a person of the team to change the decision. (Checked with Atoll. It can be wrong.)'].join('\n')

function One({ r, now, act, done, say }: { r: Review; now: number; act: Act; done: () => void; say: (words: string) => void }) {
  const [sure, setSure] = useState(false), hits = r.found.filter(f => !f.closest), near = r.found.filter(f => f.closest), open = hits.filter(f => f.shared)
  const send = async (path: string, said: string) => { try { await act(path); say(said) } catch (e) { say(message(e)) } done() }
  return <li className="pull">
    <h3><a href={r.address} target="_blank" rel="noreferrer">{r.repository} #{r.number}</a> <small>{r.mine ? `checked ${when(r.at, now)}` : `shared by ${r.by} ${when(r.at, now)}`} · {r.lines} new lines read · {r.shared ? 'the team sees this' : 'only you see this'}</small></h3>
    {hits.length > 0 ? <><p><b>✋ {hits.length === 1 ? 'One line seems' : `${hits.length} lines seem`} to go against a decision.</b> {r.helped && `${r.helped}’s model read it, and it can be wrong.`}</p>
      <ul>{hits.map((f, i) => <li key={i}><code>{where(f)}</code><br /><b>{f.subject}{f.value && `: ${f.value}`}</b>{!f.shared && ' (private: left out of the comment)'}{!f.in_force && ' (no longer in force)'}<br /><small>{f.text}</small></li>)}</ul></>
      : r.helped ? <p><b>Nothing found.</b> That does not mean that it is right. {r.helped}’s model read it, and it can miss things.</p>
      : <p><b>Not checked line by line.</b> That needs the hosted model, which is off or gave no answer. Atoll’s own rules are not good enough for code, so they claim nothing.</p>}
    {near.length > 0 && <><p>These decisions are the closest. Compare them yourself:</p><ul>{near.map(f => <li key={f.card_id}><b>{f.subject}{f.value && `: ${f.value}`}</b><br /><small>{f.text}</small></li>)}</ul></>}
    {r.notes.map(n => <p key={n}><small>{n}</small></p>)}
    {r.mine && <p className="act">
      {open.length > 0 && <button onClick={() => void navigator.clipboard.writeText(comment(r)).then(() => say('Copied. Atoll posts nothing itself: paste it on GitHub if you want to.'), () => say('Your browser did not allow copying.'))}>Copy as a comment</button>}
      {!r.shared && <button className="second" onClick={() => void send(`/api/reviews/${r.id}/share`, 'The team can see this check now.')}>Share with the team</button>}
      {sure ? <><button className="danger" onClick={() => void send(`/api/reviews/${r.id}/delete`, 'The check is deleted.')}>Delete this check</button><button className="second" onClick={() => setSure(false)}>Keep it</button></> : <button className="link" onClick={() => setSure(true)}>Delete</button>}
    </p>}
  </li>
}

/** Paste a pull request, and see which lines go against a decision. Reads only. */
export function Pull({ act, tick, now, say, helper }: { act: Act; tick: number; now: number; say: (words: string) => void; helper: boolean }) {
  const [again, setAgain] = useState(0), [list, problem] = useFresh<{ reviews: Review[] }>('/api/reviews', tick + again), [address, setAddress] = useState(''), [busy, setBusy] = useState(false), [wrong, setWrong] = useState('')
  const check = async () => {
    setBusy(true); setWrong('')
    try { await act('/api/reviews', { address }); setAddress('') } catch (e) { setWrong(message(e)) }
    setBusy(false); setAgain(n => n + 1)
  }
  return <section aria-labelledby="h-pull">
    <h2 id="h-pull">Check a pull request</h2>
    <p>Atoll reads the new lines on GitHub and compares them with the decisions in force. It never writes there, and it does not keep the code: only which decision, file and line.</p>
    {!helper && <p><small>Checking line by line needs the hosted model, which is off for your team. Without it you get the closest decisions to compare yourself.</small></p>}
    <form onSubmit={e => { e.preventDefault(); void check() }} className="ask"><label htmlFor="pull-address">Address of the pull request</label>
      <input id="pull-address" value={address} onChange={e => setAddress(e.target.value)} placeholder="https://github.com/owner/name/pull/12" maxLength={400} required autoComplete="off" />
      <button disabled={busy}>{busy ? 'Reading…' : 'Check it'}</button></form>
    {wrong && <p className="problem" role="alert">✕ {wrong}</p>}{problem && <p className="problem">✕ {problem}</p>}
    {list?.reviews.length === 0 && <p className="empty">Nothing checked yet.</p>}
    <ul className="pulls">{list?.reviews.map(r => <One key={r.id} r={r} now={now} act={act} say={say} done={() => setAgain(n => n + 1)} />)}</ul>
  </section>
}
