// The checkpoint: the real island with made-up data. It is not a part of the built site.
import { useEffect, useMemo, useState } from 'react'
import { createRoot } from 'react-dom/client'
import '../src/style.css'
import { Island } from '../src/world/Island'
import { madeUp, madeUpHarbour, madeUpTable, STEPS } from './made-up'
import './preview.css'

const start = Date.now(), ships = new URLSearchParams(location.search).get('ships'), many = Number(new URLSearchParams(location.search).get('many') ?? 0)
function Preview() {
  const [now, setNow] = useState(Date.now()), [changed, setChanged] = useState<number | null>(null), [note, setNote] = useState('')
  useEffect(() => { const t = setInterval(() => setNow(Date.now()), 500); return () => clearInterval(t) }, [])
  const { state, ripples } = useMemo(() => {
    const all = madeUp(start, now, changed)
    // ?many=30 measures speed: the same made-up AIs again, under other names
    for (let i = all.state.agents.length; i < many; i++) all.state.agents.push({ ...all.state.agents[i % 5], id: 'm' + i, name: 'Extra AI ' + i, owner: ['Asha', 'Ravi'][i % 2], state: i % 4 ? 'active' : 'asleep', task: null })
    if (new URLSearchParams(location.search).has('table')) madeUpTable(all.state)
    return all
  }, [now, changed])
  const port = useMemo(() => madeUpHarbour(ships === 'sail' ? start + 2000 : start - 60_000), [])
  useEffect(() => { document.title = 'Island, made-up data' }, [])
  const running = changed !== null && now < changed + (STEPS.done + 1) * 1000
  return (
    <div className="preview">
      <Island harbour={ships === null ? undefined : port} state={state} ripples={ripples} ready={() => { document.body.dataset.ready = 'yes' }} onAct={() => setNote('This is made-up data, so nothing was sent.')} />
      <div className="bar"><b>Made-up data</b>
        <button disabled={running} onClick={() => { setNote(''); setChanged(null); setTimeout(() => setChanged(Date.now()), 60) }}>{running ? 'The change is spreading…' : changed ? 'Show the change again' : 'Change a decision'}</button>
        <span role="status">{note || 'Drag to turn, scroll to zoom, right-drag to move, click anyone, Escape to go back.'}</span></div>
    </div>
  )
}
createRoot(document.getElementById('root')!).render(<Preview />)
