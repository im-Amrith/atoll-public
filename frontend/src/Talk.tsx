import { useEffect, useState } from 'react'
import { message } from './Ask'
import { when } from './Board'

type Quote = { id: string; subject: string; value: string; text: string; reason: string; state: string }
type Message = {
  id: string; kind: 'ask' | 'reply' | 'standin'; from: string; to: string; from_id: string; to_id: string; at: number; text: string; seen: boolean; draft: boolean; mine: boolean
  stand_in: { note: string; answer: Quote[]; nothing?: string } | null
}
export type Post = { conversations: { id: string; messages: Message[] }[]; reminders: { id: string; by: string; agent: string; agent_id: string; at: number }[] }
type Act = <T>(path: string, body?: object) => Promise<T>
export const drafts = (post: Post | null) => post?.conversations.flatMap(c => c.messages.filter(m => m.draft && m.mine)) ?? []

function One({ m, now, send }: { m: Message; now: number; send: (path: string, said: string) => Promise<void> }) {
  const [sure, setSure] = useState(false)
  return <li className={m.draft ? 'message draft' : m.kind === 'standin' ? 'message standin' : 'message'}>
    <p><b>{m.from}{m.kind === 'standin' ? '’s stand-in' : ''}</b> to {m.to} <small>{m.draft ? '○ Draft, only you see it' : m.kind === 'standin' ? 'answered by Atoll from shared cards' : m.seen ? '◉ Seen' : '✉ Not seen yet'} · {when(m.at, now)}</small></p>
    {m.stand_in ? <>
      {m.stand_in.answer.length ? <ul>{m.stand_in.answer.map(x => <li key={x.id}><b>{x.subject}{x.value && `: ${x.value}`}</b> <small>({x.state})</small><br />{x.text}{x.reason && ` Why: ${x.reason}`}</li>)}</ul>
        : <p>{m.from} shared nothing that answers this. {m.from} sees the question itself the next time it is used.</p>}</>
      : <blockquote>{m.text}</blockquote>}
    {m.draft && m.mine && <p className="act"><button onClick={() => void send(`/api/messages/${m.id}/send`, `Sent to ${m.to}.`)}>Send to {m.to}</button>
      <button className="second" onClick={() => void send(`/api/messages/${m.id}/delete`, 'The draft is gone.')}>Throw it away</button></p>}
    {!m.draft && m.mine && (sure ? <p className="act">Its words go for both sides. <button className="danger" onClick={() => void send(`/api/messages/${m.id}/delete`, 'The words are gone.')}>Delete the words</button>
      <button className="second" onClick={() => setSure(false)}>Keep them</button></p> : <button className="link" onClick={() => setSure(true)}>Delete</button>)}
  </li>
}

/** What this person's own AIs wrote and got. Their drafts wait here for a yes. */
export function Talk({ post, problem, act, now, reload, say, first }: { post: Post | null; problem: string; act: Act; now: number; reload: () => Promise<unknown>; say: (words: string) => void; first: string }) {
  const send = async (path: string, said: string) => { try { await act(path); say(said) } catch (e) { say(message(e)) } await reload() }
  useEffect(() => { if (first && post) document.getElementById('talk-' + first)?.scrollIntoView() }, [first, !post]) // eslint-disable-line
  const open = drafts(post)
  return <section aria-labelledby="h-talk">
    <h2 id="h-talk">Messages</h2>
    <p>Your AIs can ask the AIs of your team. If the other one is not at work, its stand-in answers from what it shared. Only the two owners can read the words. The team sees only that two AIs talk. Words are deleted after 30 days.</p>
    {problem && <p className="problem">✕ {problem}</p>}
    {post?.reminders.map(r => <p key={r.id} className="box"><b>{r.by} reminds you:</b> {r.agent} waits for you. Answer it in its own window. <small>{when(r.at, now)}</small> <button className="second" onClick={() => void send(`/api/reminders/${r.id}/seen`, '')}>I saw it</button></p>)}
    {open.length > 0 && <div className="box"><h3>{open.length === 1 ? 'A draft waits' : `${open.length} drafts wait`} for you</h3><p>These AIs may not share directly, so nothing was sent. Read the words before you send them.</p></div>}
    {post && post.conversations.length === 0 && <p className="empty">No messages yet. Tell your AI, for example: “Ask Ravi’s Codex which port the shop uses.”</p>}
    {post?.conversations.map(c => <ol key={c.id} id={'talk-' + c.id} className="talk">{c.messages.map(m => <One key={m.id} m={m} now={now} send={send} />)}</ol>)}
  </section>
}
