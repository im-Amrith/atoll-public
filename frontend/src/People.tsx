import { useState, type ReactNode } from 'react'
import { address, post, type Agent, type State } from './api'
import { message } from './Ask'
import { line, TOOLS } from './connect'
import { Copy, Dialog, Field, Form } from './ui'

type Act = <T>(path: string, body?: object) => Promise<T>

export function PinDialog({ onAnswer }: { onAnswer: (ok: boolean) => void }) {
  const [pin, setPin] = useState('')
  return (
    <Dialog title="Enter your PIN" onClose={() => onAnswer(false)}>
      <p>This shows that it is you, and not an AI. Atoll asks again after 30 minutes.</p>
      <Form button="Continue" onSend={async () => { await post('/api/pin/check', { pin }); onAnswer(true) }}>
        <Field label="PIN" type="password" auto="one-time-code" value={pin} onChange={setPin} required focus />
      </Form>
    </Dialog>
  )
}

export function SureDialog({ title, button, children, type, onSure, onClose }: {
  title: string; button: string; children: ReactNode; type?: string; onSure: (typed: string) => Promise<unknown>; onClose: () => void
}) {
  const [typed, setTyped] = useState('')
  return (
    <Dialog title={title} onClose={onClose}>
      {children}
      <Form button={button} tone="stop" onSend={() => onSure(typed)}>
        {type && <Field label={`Type “${type}” to confirm`} value={typed} onChange={setTyped} required focus />}
      </Form>
    </Dialog>
  )
}

export function InviteDialog({ person, act, onClose }: { person?: { id: string; name: string }; act: Act; onClose: () => void }) {
  const [name, setName] = useState('')
  const [link, setLink] = useState('')
  const who = person?.name ?? name
  async function send() {
    const path = person ? `/api/people/${person.id}/invite` : '/api/invites'
    const { invite } = await act<{ invite: string }>(path, person ? {} : { name })
    setLink(`${address()}/#invite=${invite}`)
  }
  if (link) {
    return (
      <Dialog title={`Send this link to ${who}`} onClose={onClose}>
        <p>It works once, for 7 days. It is shown only now. Send it privately, because whoever opens it becomes {who}.</p>
        <Copy text={link} label="Invite link" />
        <button onClick={onClose}>I sent it</button>
      </Dialog>
    )
  }
  return (
    <Dialog title={person ? `New key for ${person.name}` : 'Invite a person'} onClose={onClose}>
      {person && <p>{person.name}’s old key, PIN and sign-ins stop working at once, and their AIs are disconnected. They keep their cards.
        When they come back, Atoll shows them which AIs to connect again. The team sees that you did this.</p>}
      <Form button={person ? 'Cancel the old key and make a link' : 'Make an invite link'} onSend={send}>
        {!person && <Field label="Their name" value={name} onChange={setName} max={60} required focus />}
      </Form>
    </Dialog>
  )
}

export function ConnectDialog({ agents, again, act, reload, onClose }: {
  agents: Agent[]; again?: Agent; act: Act; reload: () => Promise<void>; onClose: () => void
}) {
  const [tool, setTool] = useState(TOOLS.find(t => t.id === again?.tool) ?? TOOLS[0])
  const [name, setName] = useState(again?.name ?? '')
  const [made, setMade] = useState<{ id: string; key: string } | null>(null)
  const since = made && agents.find(a => a.id === made.id)?.connected_at
  if (made) {
    const byHand = <ol className="steps">{tool.steps(address(), made.key).map((s, i) => (
      <li key={i}><p>{s.say}</p>{s.copy && <Copy text={s.copy} label={`Step ${i + 1}`} />}</li>))}</ol>
    return (
      <Dialog title={`Connect ${name || tool.name}`} onClose={onClose}>
        <p className={since ? 'connected' : 'waiting'} role="status">
          {since ? `✓ Connected at ${new Date(since).toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' })}` : '… Waiting for its first message'}</p>
        <p>The key is shown only now. Anyone with it can read what you can read in Atoll.</p>
        {tool.tested && <p className="against">⚠ {tool.tested}</p>}
        {tool.easy ? <>
          <ol className="steps">
            <li><p>Copy this line.</p><Copy text={line(tool.id, address(), made.key)} label="The line for PowerShell" /></li>
            <li><p>Open PowerShell from the Start menu, paste it with Ctrl+V and press Enter.</p></li>
            <li><p>It asks which folder your project is in. Atoll works only when you open {tool.name} in that folder.</p></li>
            <li><p>Wait for “Connected”. If something is wrong, it says what to do. {tool.after}</p></li>
          </ol>
          <p><small>It adds to your settings and never replaces them. It keeps a copy of each file it changes.</small></p>
          <details><summary>Do it by hand</summary>{byHand}</details>
        </> : byHand}
        <button onClick={onClose}>Done</button>
      </Dialog>
    )
  }
  return (
    <Dialog title={again ? `Connect ${again.name} again` : 'Connect an AI'} onClose={onClose}>
      {again && <p>It gets a new key. Paste the new line for the same folder, and it takes the place of the old one.</p>}
      <Form button="Make its key" onSend={async () => {
        const reply = await act<{ agent: { id: string }; key: string }>('/api/agents', { name: name || tool.name, tool: tool.id, again: again?.id })
        setMade({ id: reply.agent.id, key: reply.key })
        void reload()
      }}>
        <fieldset><legend>Which tool?</legend>{TOOLS.map(t => (
          <label key={t.id} className="check"><input type="radio" name="tool" checked={tool.id === t.id} onChange={() => setTool(t)} /> {t.name}</label>))}</fieldset>
        <Field label="A name for it" hint={`The team sees this. Leave it empty for “${tool.name}”.`} value={name} onChange={setName} max={60} />
      </Form>
    </Dialog>
  )
}

/** The hosted model. Off until the team's owner turns it on, and it says who gets the text. */
export function Helper({ state, act, reload, say }: { state: State; act: Act; reload: () => Promise<void>; say: (words: string) => void }) {
  const [busy, setBusy] = useState(false)
  const helper = state.helper
  if (!helper) return null
  const { company } = helper
  async function send(path: string, allowed: boolean) {
    setBusy(true)
    try {
      await act(path, { allowed })
    } catch (error) {
      say(message(error))
    }
    await reload()
    setBusy(false)
  }
  return (
    <section aria-labelledby="h-helper">
      <h2 id="h-helper">Help from a hosted model</h2>
      <p>{helper.on ? '✓ On.' : '○ Off.'} It matches questions to cards in other words, finds decisions in imported chats, and compares cards that may disagree.
        It only suggests. Atoll checks its answers, and people decide.</p>
      <p><b>When it is on, your team’s questions and shared cards are sent to {company}</b>, a company outside Atoll. Atoll removes the secrets it recognises first, but can miss some.</p>
      {state.me.owner
        ? <button className="second" disabled={busy} onClick={() => send('/api/helper', !helper.on)}>{helper.on ? `Stop sending text to ${company}` : `Allow sending text to ${company}`}</button>
        : <p><small>Only the team owner can change this.</small></p>}
      {(helper.on || helper.private) && <label className="check"><input type="checkbox" disabled={busy} checked={helper.private} onChange={e => send('/api/helper/private', e.target.checked)} /> Also
        send my private cards and the chats I import. Only you see this choice.</label>}
    </section>
  )
}
