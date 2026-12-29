import { useCallback, useEffect, useRef, useState } from 'react'
import { get, newKey, post, Refused, type State } from './api'
import { Board } from './Board'
import { Copy, Field, Form, Problem } from './ui'

const inviteInAddress = () => new URLSearchParams(location.hash.slice(1)).get('invite') ?? ''

export function App() {
  const [state, setState] = useState<State | null>(null)
  const [view, setView] = useState<'loading' | 'out' | 'in'>('loading')
  const [problem, setProblem] = useState('')
  const [fresh, setFresh] = useState('') // a new personal key, shown once
  const newest = useRef(0)

  const reload = useCallback(async () => {
    const mine = ++newest.current
    try {
      const next = await get<State>('/api/state')
      if (mine !== newest.current) return // a later request already answered
      setState(next)
      setView('in')
      setProblem('')
    } catch (error) {
      if (mine !== newest.current) return
      if (error instanceof Refused && error.status === 401) {
        setState(null)
        setView('out')
      } else {
        setProblem(error instanceof Refused ? error.message : 'Something went wrong. Reload the page.')
      }
    }
  }, [])

  useEffect(() => { void reload() }, [reload])

  useEffect(() => {
    if (view !== 'in') return
    let wait = 0
    const soon = () => { clearTimeout(wait); wait = window.setTimeout(() => void reload(), 100) }
    const live = new EventSource('/api/live')
    live.onmessage = soon
    live.onopen = soon // catch up on what was missed while disconnected
    live.onerror = () => { if (live.readyState === EventSource.CLOSED) soon() }
    // "Asleep" depends on the clock, so ask again each minute. This also reopens nothing and stores nothing.
    const minute = window.setInterval(() => void reload(), 60_000)
    return () => { live.close(); clearTimeout(wait); clearInterval(minute) }
  }, [view, reload])

  function enter(key: string) {
    history.replaceState(null, '', location.pathname) // the invite is used, so take it out of the address
    setFresh(key)
    void reload()
  }

  if (fresh) return <ShowKey value={fresh} onSaved={() => setFresh('')} /> // first, because it is shown only once
  if (view === 'loading') {
    return <main className="door"><h1>Atoll</h1>{problem
      ? <><Problem>{problem}</Problem><button onClick={() => void reload()}>Try again</button></>
      : <p role="status">Opening…</p>}</main>
  }
  if (view === 'out' || !state) return <Door onKey={enter} onSignedIn={reload} />
  if (!state.me.has_pin) return <ChoosePin onDone={reload} />
  return <Board state={state} reload={reload} offline={problem} />
}

function Door({ onKey, onSignedIn }: { onKey: (key: string) => void; onSignedIn: () => Promise<void> }) {
  const [invite, setInvite] = useState(inviteInAddress)
  const [mode, setMode] = useState<'signin' | 'new'>('signin')
  const [key, setKey] = useState('')
  const [team, setTeam] = useState('')
  const [name, setName] = useState('')
  const [request] = useState(newKey)

  useEffect(() => {
    const changed = () => setInvite(inviteInAddress())
    addEventListener('hashchange', changed)
    return () => removeEventListener('hashchange', changed)
  }, [])

  return (
    <main className="door">
      <h1>Atoll</h1>
      <p>Atoll remembers what your team decided and keeps every AI working from it.</p>
      {invite ? (
        <Form button="Join the team" onSend={async () => onKey((await post<{ key: string }>('/api/join', { invite })).key)}>
          <h2>You are invited to a team</h2>
          <p>This invite works once. Next you get a personal key to sign in with.</p>
        </Form>
      ) : mode === 'signin' ? (
        <>
          <Form button="Sign in" onSend={async () => { await post('/api/signin', { key }); await onSignedIn() }}>
            <h2>Sign in</h2>
            <Field label="Personal key" hint="It starts with atl_p_" type="password" auto="current-password"
              value={key} onChange={setKey} required />
          </Form>
          <p>No team yet? <button className="link" onClick={() => setMode('new')}>Start a new team</button></p>
        </>
      ) : (
        <>
          <Form button="Start the team" onSend={async () =>
            onKey((await post<{ key: string }>('/api/teams', { team, name }, request)).key)}>
            <h2>Start a new team</h2>
            <Field label="Team name" value={team} onChange={setTeam} max={60} required focus />
            <Field label="Your name" value={name} onChange={setName} max={60} required auto="name" />
          </Form>
          <p>Already have a key? <button className="link" onClick={() => setMode('signin')}>Sign in</button></p>
        </>
      )}
    </main>
  )
}

function ShowKey({ value, onSaved }: { value: string; onSaved: () => void }) {
  return (
    <main className="door">
      <h1>Save your key</h1>
      <p>This is how you sign in. It is shown only now, so keep it in a password manager. If you lose it, your team
        owner can send you a new invite.</p>
      <Copy text={value} label="Your personal key" />
      <button onClick={onSaved}>I saved my key</button>
    </main>
  )
}

function ChoosePin({ onDone }: { onDone: () => Promise<void> }) {
  const [pin, setPin] = useState('')
  const [again, setAgain] = useState('')
  return (
    <main className="door">
      <h1>Choose a PIN</h1>
      <p>Atoll asks for it when you agree, replace or drop a decision, so an AI can never do that for you.</p>
      <Form button="Save my PIN" onSend={async () => {
        if (pin !== again) throw new Refused(0, 'differs', 'The two PINs are not the same. Type them again.')
        await post('/api/pin', { pin })
        await onDone()
      }}>
        <Field label="PIN" hint="At least 6 digits" type="password" auto="new-password" value={pin} onChange={setPin} required focus />
        <Field label="The same PIN again" type="password" auto="new-password" value={again} onChange={setAgain} required />
      </Form>
    </main>
  )
}
