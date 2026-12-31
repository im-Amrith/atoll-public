import { Touched } from './Ripple'
import { useState } from 'react'
import { Refused, type Brief, type Card } from './api'
import { when } from './Board'
import { Dialog, Field, Form, NoPasswords, Problem } from './ui'

export type Action = 'agree' | 'object' | 'keep' | 'drop' | 'share' | 'delete'
type Act = <T>(path: string, body?: object) => Promise<T>

const name = (c: Brief) => c.value || `“${c.subject}”`

function status(c: Card): [string, string] {
  if (c.status === 'deleted') return ['✕', 'Deleted']
  if (c.status === 'replaced') return ['↷', 'Replaced']
  if (c.status === 'dropped') return ['✕', 'Dropped']
  if (c.status === 'disputed') return ['⚠', c.in_force ? 'Disputed, still in force' : 'Disputed']
  if (c.status === 'agreed') return ['✓', 'Agreed']
  if (!c.shared) return ['🔒', 'Private']
  return c.type === 'decision' ? ['…', 'Proposed'] : ['•', 'Shared']
}

export function CardItem({ card: c, now, full, onAct, onReplace, onEdit }: {
  card: Card; now: number; full?: boolean; onAct: (a: Action, c: Card) => void; onReplace: (c: Card) => void; onEdit: (c: Card) => void
}) {
  const [icon, word] = status(c)
  const live = ['proposed', 'agreed', 'disputed'].includes(c.status)
  const decision = c.type === 'decision', more = !!(c.reason || c.proof || c.source || c.may_rely_on.length || c.relies_on.length)
  const main = decision && c.shared && c.status === 'proposed' || !c.shared && c.mine || c.status === 'disputed' && c.can_settle // one main button for each row
  if (c.status === 'deleted') {
    return <li className="card gone"><span className="tag">✕ Deleted</span> A card by {c.owner}{c.shared_at && `, shared ${when(c.shared_at, now)}`}</li>
  }
  return (
    <li className={`card ${c.status} ${c.shared ? '' : 'private'}`}>
      <span className={`tag s-${c.status}${decision ? '' : ' plain-kind'}`}><span aria-hidden>{icon} </span>{word}</span>
      <h3>{c.value ? <><span className="subject">{c.subject}<span className="hide">: </span></span><em>{c.value}</em></> : <em>{c.subject}</em>}</h3>
      {full || !more ? <div className="said"><Words card={c} /></div>
        : <div className="said"><p>{c.text}</p><details><summary>Why and where it comes from</summary><Words card={c} rest /></details></div>}
      <small className="by">
        {!decision && `${c.type[0].toUpperCase()}${c.type.slice(1)}. `}
        {c.agent ? `${c.agent}, for ${c.owner}` : c.owner}
        {c.shared_at ? `, shared ${when(c.shared_at, now)}` : c.created_at ? `, written ${when(c.created_at, now)}` : ''}
        {c.agreed_by && c.agreed_at && `. Agreed by ${c.agreed_by} ${when(c.agreed_at, now)}`}
      </small>
      {c.objections.map((o, i) => <p key={i} className="against">⚠ {o.by} objects: {o.reason}</p>)}
      {c.status === 'disputed' && !c.can_settle && <small>{c.settler} settles this.</small>}
      {live && c.clashes.map(x => <p key={x.other.id} className="against">
        ⚠ Disagrees with {x.other.shared ? `${x.other.owner}’s card` : 'your private card'}: {x.other.value}{x.other.in_force && ', which is in force'}</p>)}
      {live && <div className="actions">
        {decision && c.shared && c.status === 'proposed' && <button onClick={() => onAct('agree', c)}>Agree to {name(c)}</button>}
        {!c.shared && c.mine && <button onClick={() => onAct('share', c)}>Share with the team</button>}
        {c.status === 'disputed' && c.can_settle && <button onClick={() => onAct('keep', c)}>Keep {name(c)}</button>}
        {decision && c.shared && <button className="link" onClick={() => onAct('object', c)}>Object</button>}
        {decision && c.in_force && <button className={main ? 'link' : 'second'} onClick={() => onReplace(c)}>Change this decision</button>}
        {c.mine && c.status === 'proposed' && <button className="link" onClick={() => onEdit(c)}>Edit</button>}
        {(c.status === 'disputed' ? c.can_settle : c.in_force || (c.shared && c.can_settle && (decision || !c.mine))) &&
          <button className="link" onClick={() => onAct('drop', c)}>Drop</button>}
        {c.mine && !c.in_force && <button className="link" onClick={() => onAct('delete', c)}>Delete</button>}
      </div>}
      {!live && c.mine && <div className="actions"><button className="link" onClick={() => onAct('delete', c)}>Delete</button></div>}
    </li>
  )
}

const isLink = (source: string) => /^https?:\/\//.test(source)

export function Words({ card: c, rest }: { card: Card; rest?: boolean }) {
  return <>
    {!rest && <p>{c.text}</p>}
    {c.reason && <p><b>Why:</b> {c.reason}</p>}
    {c.proof && <blockquote>{c.proof}</blockquote>}
    {c.source && <p>{isLink(c.source) ? <a href={c.source} target="_blank" rel="noreferrer noopener">Open the source</a> : <><b>From:</b> {c.source}</>}</p>}
    {c.may_rely_on.length > 0 && <p><small>May rely on {c.may_rely_on.map(x => `${x.subject}${x.value && `: ${x.value}`}`).join(', ')}. Nobody confirmed that.</small></p>}
    {c.relies_on.length > 0 && <p><b>Relies on:</b> {c.relies_on.map(x => `${x.subject}${x.value && `: ${x.value}`}`).join(', ')}</p>}
  </>
}

const ACTS: Record<Action, { path: string; title: (c: Card) => string; button: (c: Card) => string; say: string; done: string }> = {
  agree: { path: 'agree', title: c => `Agree to ${name(c)}?`, button: c => `Agree to ${name(c)}`, done: 'You agreed',
    say: 'This becomes the team’s decision, with your name on it.' },
  object: { path: 'object', title: c => `Object to ${name(c)}`, button: () => 'Send my objection', done: 'You objected to',
    say: 'It becomes a disagreement. A decision in force stays in force until it is settled.' },
  keep: { path: 'settle', title: c => `Keep ${name(c)}?`, button: c => `Keep ${name(c)}`, done: 'You settled',
    say: 'This settles the objections. The people who objected can see that you kept it.' },
  drop: { path: 'drop', title: c => `Drop ${name(c)}?`, button: c => `Drop ${name(c)}`, done: 'You dropped',
    say: 'It is no longer the team’s decision. The card stays in the record.' },
  share: { path: 'share', title: c => `Share ${name(c)}?`, button: () => 'Share with the team', done: 'You shared',
    say: 'Everyone in the team, and their AIs, can read this. They see only the date you shared it.' },
  delete: { path: 'delete', title: c => `Delete ${name(c)}?`, button: () => 'Delete the text for ever', done: 'You deleted',
    say: 'The text, proof and source are removed for ever. If it was shared, a marker stays with your name and no text.' },
}

/** Shows the exact card the person is acting on. If it changed meanwhile, shows the new text and asks again. */
export function ActDialog({ action, card: first, act, onClose, onDone }: {
  action: Action; card: Card; act: Act; onClose: () => void; onDone: (said: string, page?: 'ripple') => void
}) {
  const [card, setCard] = useState(first)
  const [changed, setChanged] = useState('')
  const [reason, setReason] = useState('')
  const what = ACTS[action]
  async function send() {
    const body = {
      agree: { replacing: card.would_replace.map(x => ({ id: x.id, version: x.version })) },
      object: { reason }, keep: { keep: true }, drop: {}, share: {}, delete: {},
    }[action]
    try {
      await act(`/api/cards/${card.id}/${what.path}`, { version: card.version, ...body })
      const change = action === 'agree' && card.would_replace.length > 0 || action === 'drop' && card.in_force
      onDone(`${what.done} “${card.subject}”.${change ? ' Here is what has to catch up.' : ''}`, change ? 'ripple' : undefined)
    } catch (error) {
      if (!(error instanceof Refused) || !error.card) throw error
      setCard(error.card)
      setChanged(error.message)
    }
  }
  return (
    <Dialog title={what.title(card)} onClose={onClose}>
      <Problem>{changed}</Problem>
      <div className={changed ? 'exact new' : 'exact'}>
        <h3>{card.subject}{card.value && <>: <em>{card.value}</em></>}</h3>
        <Words card={card} />
        {card.objections.map((o, i) => <p key={i} className="against">⚠ {o.by} objects: {o.reason}</p>)}
      </div>
      <p>{what.say}</p>
      {action === 'agree' && card.would_replace.map(x => <p key={x.id} className="against">↷ It replaces <b>{x.subject}: {x.value}</b>, which is in force now.</p>)}
      {(action === 'delete' || action === 'drop') && card.relied_on_by.length > 0 &&
        <p className="against">⚠ These rely on it: {card.relied_on_by.map(x => x.subject).join(', ')}</p>}
      {(action === 'agree' && card.would_replace.length > 0 || action === 'drop' && card.in_force) && <Touched id={card.id} />}
      <Form button={what.button(card)} onSend={send} tone={action === 'delete' || action === 'drop' ? 'stop' : undefined}>
        {action === 'object' && <NoPasswords />}
        {action === 'object' && <Field label="Why do you object?" value={reason} onChange={setReason} max={300} long required focus />}
      </Form>
    </Dialog>
  )
}

export function WriteDialog({ replaces, edit, explains, act, onClose, onDone }: {
  replaces?: Card; edit?: Card; explains?: Card; act: Act; onClose: () => void; onDone: (said: string) => void
}) {
  const from = edit ?? replaces
  const [type, setType] = useState(edit?.type ?? (explains ? 'fact' : 'decision'))
  const [subject, setSubject] = useState(from?.subject ?? (explains ? `Why ${explains.value || explains.subject}`.slice(0, 80) : ''))
  const [value, setValue] = useState(edit?.value ?? '')
  const [text, setText] = useState(edit?.text ?? '')
  const [reason, setReason] = useState(edit?.reason ?? '')
  const [proof, setProof] = useState(edit?.proof ?? '')
  const [source, setSource] = useState(edit && isLink(edit.source) ? edit.source : '')
  const [shared, setShared] = useState(!!replaces || !!explains?.shared)
  const [now, setNow] = useState<Card | null>(null) // the card, if it changed while this was open
  const [problem, setProblem] = useState('')
  async function send() {
    const imported = edit && edit.source && !isLink(edit.source) // says who said it, so it is not typed by hand
    const words = { subject, value, text, reason, proof, ...(imported && !source ? {} : { source }) }
    if (edit) {
      try {
        await act(`/api/cards/${edit.id}/edit`, { version: (now ?? edit).version, ...words })
      } catch (error) {
        if (!(error instanceof Refused) || !error.card) throw error
        setNow(error.card)
        setProblem('This card changed after you opened it. Compare it with yours below. Saving now replaces what it says.')
        return
      }
    } else await act('/api/cards', { type, shared, replaces: replaces?.id ?? null, ...(explains ? { relies_on: [explains.id] } : {}), ...words })
    onDone(edit ? 'Your changes are saved.' : replaces ? 'The change is proposed. The old decision stays in force until someone agrees the new one.' : 'The card is saved.')
  }
  return (
    <Dialog title={edit ? 'Edit this card' : replaces ? `Change “${replaces.subject}”` : explains ? `Explain “${explains.subject}”` : 'Write a card'} onClose={onClose}>
      {replaces && <p>Now in force: <b>{replaces.value || replaces.text}</b>. Agreed text cannot be edited, so this writes a new card that replaces it once someone agrees.</p>}
      <Problem>{problem}</Problem>
      {now && <div className="exact new"><small>It says now:</small><h3>{now.subject}{now.value && <>: <em>{now.value}</em></>}</h3><Words card={now} /></div>}
      <Form button={edit ? 'Save the changes' : replaces ? 'Propose this change' : shared ? 'Save and share' : 'Save as private'} onSend={send}>
        <NoPasswords />
        {!edit && !replaces && !explains && <div className="field"><label htmlFor="type">What is it?</label>
          <select id="type" value={type} onChange={e => setType(e.target.value)}>
            <option value="decision">A decision</option><option value="fact">A fact</option><option value="task">A task</option>
            <option value="question">A question</option><option value="limit">A limit</option></select></div>}
        <Field label="Subject" hint="A few words, such as Database" example="Database" value={subject} onChange={setSubject} max={80} required />
        <Field label={type === 'decision' ? 'What is the choice?' : 'Value, if it has one'} hint="Such as Postgres" example="Postgres" value={value} onChange={setValue} max={120} required={type === 'decision'} focus={!!replaces} />
        <Field label="In one sentence" example="We keep the bookings in Postgres." value={text} onChange={setText} max={500} long required />
        <Field label="Why? (optional)" example="Two people booked the same room." value={reason} onChange={setReason} max={500} long />
        <Field label="Proof (optional)" hint="A short quote of up to 300 characters" value={proof} onChange={setProof} max={300} long />
        <Field label="Link to the source (optional)" hint="Starts with https://" value={source} onChange={setSource} type="url" />
        {!edit && !replaces && <label className="check"><input type="checkbox" checked={shared} onChange={e => setShared(e.target.checked)} /> Share it with the team now</label>}
      </Form>
    </Dialog>
  )
}
