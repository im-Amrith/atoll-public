import { useCallback, useEffect, useRef, useState } from 'react'
import { get, justAnswered, newKey, post, Refused, whenWaking, type State } from './api'
import { Board } from './Board'
import { hadDemo, TryDemo } from './Demo'
import { Mark } from './Icons'
import { Copy, Field, Form, Problem } from './ui'

const inviteInAddress = () => new URLSearchParams(location.hash.slice(1)).get('invite') ?? ''

/** Shown on top of any page while Atoll does not answer. It goes away by itself. */
export function App() {
  const [waking, setWaking] = useState(false)
  useEffect(() => { whenWaking(setWaking); return () => whenWaking(() => {}) }, [])
  return (
    <>
      <div role="status" className="waking" popover="manual" ref={box => {
        // In the top layer, so that an open dialog cannot cover it.
        if (box && waking !== box.matches(':popover-open')) box.togglePopover(waking)
      }}>{waking && (justAnswered() ? <><b>Atoll is busy.</b> Your answer is on its way. Leave this page open.</> : <><b>Atoll is waking up.</b> This can take about a minute. Leave this page open: it continues by itself.</>)}</div>
      <Pages />
    </>
  )
}

function Pages() {
  const [state, setState] = useState<State | null>(null)
  const [view, setView] = useState<'loading' | 'out' | 'in'>('loading')
  const [problem, setProblem] = useState('')
  const [fresh, setFresh] = useState('') // a new personal key, shown once
  const newest = useRef(0), took = useRef(0) // how long the last look took, in milliseconds
  const loading = useRef<Promise<void> | null>(null), again = useRef<Promise<void> | null>(null)

  const load = useCallback(async () => {
    const mine = ++newest.current, start = Date.now()
    try {
      const next = await get<State>('/api/state')
      took.current = Date.now() - start
      if (mine !== newest.current) return // a later request already answered
      setState(next)
      hadDemo(!!next.demo)
      setView('in')
      setProblem('')
    } catch (error) {
      if (mine !== newest.current) return
      if (again.current) return // a newer look follows at once, and this one may be about a copy that was just replaced
      if (error instanceof Refused && error.status === 401) {
        setState(null)
        setView('out')
      } else {
        setProblem(error instanceof Refused ? error.message : 'Something went wrong. Reload the page.')
      }
    }
  }, [])

  /** One at a time. Whoever asks meanwhile shares the next one, which starts after their change, so it holds it. */
  const reload = useCallback((): Promise<void> => {
    const start = () => (loading.current = load().finally(() => { loading.current = null }))
    if (!loading.current) return start()
    return again.current ??= loading.current.then(() => { again.current = null; return start() })
  }, [load])

  useEffect(() => { void reload() }, [reload])

  // In the demo a script makes two changes within a moment, many times over, so the page waits for both. The free server is small, and every look costs it time.
  const calm = state?.demo ? 1200 : 100
  useEffect(() => {
    if (view !== 'in') return
    let wait = 0
    const soon = () => { clearTimeout(wait); wait = window.setTimeout(() => void reload(), Math.max(calm, Math.min(6000, 2 * took.current))) } // a busy server is asked less often
    let live: EventSource, again = 0
    function connect() {
      live = new EventSource('/api/live')
      live.onmessage = soon
      live.onopen = soon // catch up on what was missed while disconnected
      live.onerror = () => {
        // The browser tries again after a lost connection, but gives up for good after an answer such as "waking up".
        if (live.readyState !== EventSource.CLOSED) return
        soon() // if the sign-in ended, this shows the sign-in page and stops all of this
        clearTimeout(again)
        again = window.setTimeout(connect, 5_000)
      }
    }
    connect()
    return () => { live.close(); clearTimeout(wait); clearTimeout(again) }
  }, [view, reload, calm])

  // A demo copy ends by itself. Then the first page offers a new one.
  const left = state?.demo ? state.demo.until - state.now : 0
  useEffect(() => {
    if (left <= 0) return
    const end = window.setTimeout(() => void reload(), left + 1500)
    return () => clearTimeout(end)
  }, [left, reload])

  // An active AI turns to "asleep" by the clock alone, so look again. Otherwise stay quiet, so that a free server
  // and its database can rest.
  const active = view === 'in' && !!state?.agents.some(a => a.state === 'active')
  useEffect(() => {
    if (!active) return
    const minute = window.setInterval(() => { if (!document.hidden) void reload() }, 60_000)
    const back = () => { if (!document.hidden) void reload() }
    document.addEventListener('visibilitychange', back)
    return () => { clearInterval(minute); document.removeEventListener('visibilitychange', back) }
  }, [active, reload])

  function enter(key: string) {
    history.replaceState(null, '', location.pathname) // the invite is used, so take it out of the address
    setFresh(key)
    void reload()
  }

  if (fresh) return <ShowKey value={fresh} onSaved={() => setFresh('')} /> // first, because it is shown only once
  if (view === 'loading') {
    return <main className="door"><h1><Mark size={44} />Atoll</h1>{problem
      ? <><Problem>{problem}</Problem><button onClick={() => void reload()}>Try again</button></>
      : <p role="status">Opening…</p>}</main>
  }
  // an invite link wins over a demo that is still open
  if (view === 'out' || !state || state.demo && inviteInAddress()) return <Door onKey={enter} onSignedIn={reload} />
  if (!state.me.has_pin) return <ChoosePin onDone={reload} />
  return <Board key={state.team.id} state={state} reload={reload} offline={problem} />
}

function Door({ onKey, onSignedIn }: { onKey: (key: string) => void; onSignedIn: () => Promise<void> }) {
  const [invite, setInvite] = useState(inviteInAddress)
  const [mode, setMode] = useState<'signin' | 'new'>('signin')
  const [key, setKey] = useState('')
  const [team, setTeam] = useState('')
  const [name, setName] = useState('')
  const [code, setCode] = useState('')
  // The server decides. This only saves people on their own computer from a field they do not need.
  const [askCode, setAskCode] = useState(!['127.0.0.1', 'localhost'].includes(location.hostname))
  const [request] = useState(newKey)

  useEffect(() => {
    const changed = () => setInvite(inviteInAddress())
    addEventListener('hashchange', changed)
    return () => removeEventListener('hashchange', changed)
  }, [])

  return (
    <main className={invite ? 'door' : 'door first'}>
      <h1><Mark size={44} />Atoll</h1>
      <p className="lead">Atoll remembers what your team decided and keeps every AI working from it.</p>
      {!invite && <TryDemo onIn={onSignedIn} />}
      {invite ? (
        <Form button="Join the team" onSend={async () => onKey((await post<{ key: string }>('/api/join', { invite })).key)}>
          <h2>You are invited to a team</h2>
          <p>This invite works once. Next you get a personal key to sign in with.</p>
        </Form>
      ) : mode === 'signin' ? (
        <>
          <Form button="Sign in" onSend={async () => { await post('/api/signin', { key }); await onSignedIn() }}>
            <h2>Already in a team? Sign in</h2>
            <Field label="Personal key" hint="It starts with atl_p_" type="password" auto="current-password"
              value={key} onChange={setKey} required />
          </Form>
          <p>No team yet? <button className="link" onClick={() => setMode('new')}>Start a new team</button></p>
        </>
      ) : (
        <>
          <Form button="Start the team" onSend={async () => {
            try {
              onKey((await post<{ key: string }>('/api/teams', { team, name, code }, request)).key)
            } catch (error) {
              if (error instanceof Refused && error.code === 'code_needed') setAskCode(true)
              throw error
            }
          }}>
            <h2>Start a new team</h2>
            <Field label="Team name" value={team} onChange={setTeam} max={60} required focus />
            <Field label="Your name" value={name} onChange={setName} max={60} required auto="name" />
            {askCode && <Field label="Setup code" hint="Whoever runs this site has it. It stops strangers from starting teams here."
              type="password" value={code} onChange={setCode} required />}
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
