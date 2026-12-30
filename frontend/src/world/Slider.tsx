import { useEffect, useState } from 'react'
import { get } from '../api'
import { sentence } from '../Board'
import type { Past } from './replay.ts'

const SPEEDS = [1, 4, 10]
const stamp = (at: number, days: boolean) => new Date(at).toLocaleString(undefined, { ...(days ? { weekday: 'short', day: 'numeric', month: 'short' } : {}), hour: '2-digit', minute: '2-digit', second: '2-digit' })

/** The slider is the island's clock. */
export function Slider({ past, at, playing, speed, week, problem, onAt, onPlay, onSpeed, onWeek, onLive }: {
  past: Past; at: number; playing: boolean; speed: number; week: boolean; problem: string
  onAt: (at: number) => void; onPlay: () => void; onSpeed: (n: number) => void; onWeek: () => void; onLive: () => void
}) {
  const [log, setLog] = useState('')
  useEffect(() => { let gone = false; get<{ intact: boolean }>('/api/log/check').then(x => { if (!gone) setLog(x.intact ? '✓ The record is intact' : '! The record was changed from outside') }, () => {}); return () => { gone = true } }, [])
  const days = new Date(past.from).toDateString() !== new Date(past.to).toDateString(), long = Math.max(1, past.to - past.from)
  const acts = past.events.filter(e => e.kind !== 'task_changed'), last = past.events.find(e => e.at <= at)
  const jump = (way: 1 | -1) => { const all = past.events.map(e => e.at), to = way > 0 ? all.findLast(t => t > at) : all.find(t => t < at - 1500); onAt(to ?? (way > 0 ? past.to : past.from)) }
  return <section className="replay" aria-label="Replay">
    <p className="what"><b>{stamp(at, days)}</b> <span>{last ? sentence(last) : 'Nothing happened yet.'}</span></p>
    <div className="track">
      <div className="ticks" aria-hidden>{acts.slice(0, 400).map(e => <i key={e.id} style={{ left: `${((e.at - past.from) / long) * 100}%` }} />)}</div>
      <input type="range" min={past.from} max={past.to} step={1000} value={at} aria-label="Time" aria-valuetext={`${stamp(at, true)}. ${last ? sentence(last) : ''}`} onChange={e => { const to = Number(e.target.value); onAt(to + 1000 > past.to ? past.to : to) }} />
    </div>
    <div className="keys">
      <button onClick={onPlay}>{playing ? '‖ Pause' : at >= past.to ? '↺ Play again' : '▶ Play'}</button>
      <button className="second" onClick={() => jump(-1)} aria-label="Earlier event">‹ Event</button><button className="second" onClick={() => jump(1)} aria-label="Next event">Event ›</button>
      <label><span>Speed</span> <select value={speed} onChange={e => onSpeed(Number(e.target.value))}>{SPEEDS.map(s => <option key={s} value={s}>{s}×</option>)}</select></label>
      <label><span>Show</span> <select value={week ? 'week' : 'day'} onChange={onWeek}><option value="day">Last 24 hours</option><option value="week">Last 7 days</option></select></label>
      <button className="second" onClick={onLive}>Back to now</button>
      <small role="status">{problem || log}</small>
    </div>
  </section>
}
