import { useState } from 'react'
import { get, post, Refused, upload, type Card, type Find, type Import as Job, type ToMove } from './api'
import { useFresh } from './Ask'
import { when } from './Board'
import { Field, Form, NoPasswords, Problem } from './ui'

type Act = <T>(path: string, body?: object) => Promise<T>
type Way = 'paste' | 'file' | 'github'
const WAYS: [Way, string][] = [['paste', 'Paste a chat'], ['file', 'Upload a file'], ['github', 'Read from GitHub']]
const busy = (j: Job) => j.state === 'cleaning' || j.state === 'reading'

export function Imports({ act, tick, now, reload, onMove, first, demo }: { demo: boolean; first: string; act: Act; tick: number; now: number; reload: () => Promise<void>; onMove: (m: ToMove) => void }) {
  const [move, setMove] = useState<ToMove | null>(null)
  const [open, setOpen] = useState(first)
  const [mine, setMine] = useState(0)
  const [found, problem] = useFresh<{ imports: Job[]; github_token: boolean }>('/api/imports', tick + mine)
  if (open) return <Review id={open} act={act} tick={tick} reload={reload} onBack={m => { setOpen(''); setMine(mine + 1); setMove(m?.cards ? m as ToMove : null) }} />
  const state = (j: Job) => j.state === 'cleaning' ? 'Removing secrets…' : j.state === 'reading' ? `Reading part ${Math.min(j.read + 1, j.parts)} of ${j.parts}…`
    : j.state === 'review' ? j.waiting ? `${j.waiting} to review` : 'Ready to finish' : j.state === 'done' ? `Finished, ${j.kept} kept` : j.state === 'failed' ? 'Did not work' : 'Stopped'
  return (
    <section aria-labelledby="h-import">
      <h2 id="h-import">Import decisions you already made</h2>
      {move && <div className="box" role="status"><p><b>You kept {move.cards.length} {move.cards.length === 1 ? 'card' : 'cards'}.</b> Do you want to go on with this chat in a new one?</p>
        <button onClick={() => onMove(move)}>Move this chat</button> <button className="link" onClick={() => setMove(null)}>Not now</button></div>}
      <p>Atoll reads a chat or notes and proposes cards, each with an exact quote. You choose what to keep. Nothing counts as agreed until a person agrees it, and only you see an import.</p>
      <p>Atoll’s reader uses simple rules and misses many decisions. <b>An AI you connected reads better.</b> Paste the chat there and say: <q>Record every decision in this chat in Atoll with share_card. Keep each one private, and use the exact words as proof.</q></p>
      <Start demo={demo} token={!!found?.github_token} onStarted={id => { setMine(mine + 1); setOpen(id) }} />
      <Problem>{problem}</Problem>
      {found && found.imports.length > 0 && <><h3>Your imports</h3><ul className="plain">{found.imports.map(j => (
        <li key={j.id} className="row"><span><b>{j.name}</b> <small>{when(j.created_at, now)}</small></span>
          <span className="actions"><span className="tag">{state(j)}</span>
            {(busy(j) || j.state === 'review' || j.keep_text || j.problem) && <button className="link" aria-label={`Open ${j.name}`} onClick={() => setOpen(j.id)}>{j.state === 'review' ? 'Review' : 'Open'}</button>}</span></li>))}</ul></>}
    </section>
  )
}

function Start({ token, onStarted, demo }: { demo: boolean; token: boolean; onStarted: (id: string) => void }) {
  const [way, setWay] = useState<Way>('paste')
  const [text, setText] = useState('')
  const [name, setName] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const [repository, setRepository] = useState('')
  const [same, setSame] = useState('')
  async function send(again = false) {
    const words = way === 'file' ? file : null
    if (way === 'file' && !words) throw new Refused(0, 'no_file', 'Choose a file first.')
    if (words && words.size > 5_000_000) throw new Refused(0, 'too_big', 'This file is larger than 5 MB. Export fewer days, or send a part of it.')
    const made = words ? await upload<{ id: string; again: boolean }>(`/api/imports/file?again=${again}`, words)
      : way === 'paste' ? await post<{ id: string; again: boolean }>('/api/imports/text', { text, name: name || 'Pasted chat', again })
        : await post<{ id: string; again: boolean }>('/api/imports/github', { repository, again })
    if (made.again && !again) setSame(made.id)
    else onStarted(made.id)
  }
  return <div className="start">
    <div className="actions" role="group" aria-label="Where are the decisions?">{WAYS.filter(([w]) => !demo || w !== 'github').map(([w, label]) => (
      <button key={w} className={way === w ? '' : 'second'} aria-pressed={way === w} onClick={() => { setWay(w); setSame('') }}>{label}</button>))}</div>
    <Form button={way === 'github' ? 'Read this repository' : way === 'file' ? 'Read this file' : 'Read this chat'} onSend={() => send()}>
      <NoPasswords />
      {way === 'paste' && <>
        <Field label="The chat or notes" hint="Copy it from WhatsApp, Slack, ChatGPT, Claude or your notes" value={text} onChange={v => { setText(v); setSame('') }} long required />
        <Field label="Name (optional)" hint="Such as Product chat, November" value={name} onChange={setName} max={120} /></>}
      {way === 'file' && <div className="field"><label htmlFor="file">File, up to 5 MB</label>
        <small id="fileh">A Slack export (.zip), a WhatsApp export, or notes saved as .txt or .md</small>
        <input id="file" type="file" aria-describedby="fileh" accept=".zip,.txt,.md,.markdown,.csv,.json,text/*" onChange={e => { setFile(e.target.files?.[0] ?? null); setSame('') }} /></div>}
      {way === 'github' && <Field label="Repository" hint={`Written as owner/name. ${token ? 'Private ones work if the server’s token may read them.' : 'Only public ones.'} Atoll reads the newest issues, pull requests and comments, and changes nothing.`}
        value={repository} onChange={setRepository} max={140} required />}
    </Form>
    {same && <div className="exact" role="status"><p>You imported exactly this before.</p><div className="actions">
      <button onClick={() => onStarted(same)}>Open that import</button>
      <button className="second" onClick={() => void send(true).catch(() => setSame(''))}>Read it again</button></div></div>}
  </div>
}

const GROUPS: [string, (f: Find) => boolean][] = [
  ['Likely decisions', f => !f.maybe && f.type === 'decision'], ['Open questions and ruled-out ideas', f => !f.maybe && f.type !== 'decision'], ['Maybe', f => f.maybe]]

function Review({ id, act, tick, reload, onBack }: { id: string; act: Act; tick: number; reload: () => Promise<void>; onBack: (move?: Partial<ToMove>) => void }) {
  const [mine, setMine] = useState(0)
  const [found, problem] = useFresh<{ import: Job; finds: Find[] }>(`/api/imports/${id}`, tick + mine)
  const [keep, setKeep] = useState(false)
  const again = () => setMine(n => n + 1)
  const back = <button className="link" onClick={() => onBack()}>← All imports</button>
  if (!found) return <section>{back}<Problem>{problem}</Problem>{!problem && <p role="status">Opening…</p>}</section>
  const { import: job, finds } = found
  const waiting = finds.filter(f => f.state === 'waiting'), skipped = finds.filter(f => f.state === 'skipped')
  return (
    <section aria-labelledby="h-review" className="review">
      {back}
      <h2 id="h-review">{job.name}</h2>
      <p role="status">{job.state === 'cleaning' ? 'Removing secrets before anything is saved. Keep Atoll running until this is done.'
        : job.state === 'reading' ? `Reading part ${Math.min(job.read + 1, job.parts)} of ${job.parts}. You can already review what was found, or close this page and come back.`
          : job.state === 'review' ? finds.length ? `${waiting.length} of ${finds.length} proposals left to review.` : 'Atoll found nothing that sounds like a decision. It uses simple rules, so it can miss some. You can write a card yourself.'
            : job.state === 'done' ? `This review is finished. You kept ${job.kept}.` : ''}</p>
      {busy(job) && <progress value={job.read} max={job.parts || 1} aria-label="Parts read" />}
      {job.used_model && <small>{job.used_model} helped to find doubtful ones. Every quote is checked against the text.</small>}
      <Problem>{job.problem}</Problem>
      {GROUPS.map(([title, fits]) => { const some = waiting.filter(fits); return some.length > 0 && <div key={title}>
        <h3>{title} <span className="count">{some.length}</span></h3>
        {title === 'Maybe' && <p>Nobody said clearly that these are settled. About half of them are not decisions, so skip those.</p>}
        <ul className="cards">{some.map(f => <Proposal key={f.id} find={f} job={id} act={act} onDone={() => { again(); void reload() }} />)}</ul></div> })}
      {skipped.length > 0 && <details><summary>Skipped ({skipped.length})</summary><ul className="plain">{skipped.map(f => (
        <li key={f.id}>“{f.proof}” <button className="link" onClick={() => act(`/api/imports/${id}/finds/${f.id}/skip?back=true`).then(again, again)}>Bring back</button></li>))}</ul></details>}
      {job.state === 'review' && <Form button="Finish this review" onSend={async () => { onBack((await act<{ move: Partial<ToMove> }>(`/api/imports/${id}/finish`, { keep_text: keep })).move) }}>
        <p>{keep ? 'Atoll keeps the text, without the secrets it found. Only you can read it, and an AI only if you let it look something up when you move this chat.' : 'Finishing deletes the imported text and everything you did not keep.'}
          {!keep && job.delete_at && ` Without that, it is deleted on ${new Date(job.delete_at).toLocaleDateString(undefined, { day: 'numeric', month: 'long' })}.`}</p>
        <label className="check"><input type="checkbox" checked={keep} onChange={e => setKeep(e.target.checked)} /> Keep the imported text</label></Form>}
      {busy(job) && <Form button="Stop and delete it" tone="stop" onSend={async () => { await act(`/api/imports/${id}/finish`); onBack() }} />}
      {job.keep_text && <KeptText job={job} onDelete={async () => { await act(`/api/imports/${id}/finish`, { keep_text: false }); onBack() }} />}
    </section>
  )
}

function KeptText({ job, onDelete }: { job: Job; onDelete: () => Promise<void> }) {
  const [part, setPart] = useState<{ text: string; number: number } | null>(null)
  const show = async (n: number) => setPart(await get(`/api/imports/${job.id}/text/${n}`))
  return <>
    {part ? <><pre tabIndex={0} aria-label={`Part ${part.number + 1}`}>{part.text}</pre>
      <div className="actions"><button className="second" disabled={part.number === 0} onClick={() => void show(part.number - 1)}>Earlier part</button>
        <button className="second" disabled={part.number + 1 >= job.parts} onClick={() => void show(part.number + 1)}>Later part</button>
        <span>Part {part.number + 1} of {job.parts}</span></div></>
      : <button className="second" onClick={() => void show(0)}>Read the kept text</button>}
    <Form button="Delete the kept text" tone="stop" onSend={onDelete} />
  </>
}

function Proposal({ find: f, job, act, onDone }: { find: Find; job: string; act: Act; onDone: () => void }) {
  const [subject, setSubject] = useState(f.subject)
  const [value, setValue] = useState(f.value)
  const [text, setText] = useState(f.text)
  const [reason, setReason] = useState(f.reason)
  const [proof, setProof] = useState(f.proof)
  const [share, setShare] = useState(false)
  const [shown, setShown] = useState<string[]>([])
  const path = `/api/imports/${job}/finds/${f.id}`
  const all = [subject, value, text, reason, proof]
  function putBack(mark: string, words: string) {
    for (const [old, set] of [[subject, setSubject], [value, setValue], [text, setText], [reason, setReason], [proof, setProof]] as const) set(old.replaceAll(mark, words))
  }
  const marks = Object.entries(f.hidden).filter(([mark]) => all.some(x => x.includes(mark)))
  return (
    <li className="card">
      <blockquote>{proof}</blockquote>
      <small>From {f.source}</small>
      {(f.before || f.after) && <details><summary>Show the words around it</summary><p className="around">{f.before}<mark>{f.proof}</mark>{f.after}</p></details>}
      {marks.map(([mark, words]) => <p key={mark} className="against">{mark} might be a secret. {shown.includes(mark) ? <><b>{words}</b> <button type="button" className="link" onClick={() => putBack(mark, words)}>Put it back</button></>
        : <button type="button" className="link" onClick={() => setShown([...shown, mark])}>Show it</button>}</p>)}
      <Form button={share ? 'Keep and share' : 'Keep as private'} onSend={async () => {
        await act<{ card: Card }>(`${path}/keep`, { type: f.type, subject, value, text, reason, proof, shared: share })
        onDone()
      }}>
        <Field label="Subject" value={subject} onChange={setSubject} max={80} required />
        <Field label="What was the choice?" value={value} onChange={setValue} max={120} required />
        <Field label="In one sentence" value={text} onChange={setText} max={500} long required />
        <Field label="Why? (optional)" value={reason} onChange={setReason} max={500} long />
        <label className="check"><input type="checkbox" checked={share} onChange={e => setShare(e.target.checked)} /> Share it with the team now</label>
      </Form>
      <button className="second skip" onClick={() => act(`${path}/skip`).then(onDone, onDone)}>Skip</button>
    </li>
  )
}
