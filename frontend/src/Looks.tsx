import { useState } from 'react'
import { nameOfLook, PEOPLE, PETS } from './faces.ts'

/** Choosing the character of one's own AI, or one's own. The ones that others chose stay with them. */
export function Looks({ kind, now, taken, onChoose }: { kind: 'ai' | 'person'; now: string | null; taken: (string | null)[]; onChoose: (look: string | null) => Promise<unknown> | void }) {
  const [problem, setProblem] = useState('')
  const choose = async (look: string | null) => { setProblem(''); try { await onChoose(look) } catch (e) { setProblem(e instanceof Error ? e.message : 'That did not work. Try again.') } }
  return <details className="looks"><summary>Change {kind === 'ai' ? 'its' : 'your'} character</summary>
    <div role="group" aria-label="Characters">{(kind === 'ai' ? PETS : PEOPLE).map(look => {
      const other = look !== now && taken.includes(look)
      return <button key={look} type="button" className={look === now ? '' : 'second'} aria-pressed={look === now} disabled={other} title={other ? `${nameOfLook(look)}: somebody has it` : nameOfLook(look)} aria-label={nameOfLook(look)} onClick={() => void choose(look)}>
        <img src={`${import.meta.env.BASE_URL}world/${kind === 'ai' ? `cube-pets/faces/animal-${look}` : `mini-characters/faces/character-${look}`}.png`} alt="" width="56" height="56" loading="lazy" /></button> })}</div>
    {now && <button type="button" className="link" onClick={() => void choose(null)}>Let Atoll pick one</button>}
    {problem && <p className="problem">✕ {problem}</p>}
  </details>
}
