import { useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { Refused } from './api'

export function Dialog({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null)
  const id = useId()
  useEffect(() => {
    const dialog = ref.current!
    dialog.showModal()
    return () => dialog.close()
  }, [])
  return (
    <dialog ref={ref} aria-labelledby={id} onCancel={e => { e.preventDefault(); onClose() }}
      onClose={() => { if (ref.current && !ref.current.open) onClose() }}>
      <header>
        <h2 id={id}>{title}</h2>
        <button type="button" className="quiet" onClick={onClose} aria-label="Close">✕</button>
      </header>
      {children}
    </dialog>
  )
}

/** Rules cannot catch every secret, so say it where people type. */
export const NoPasswords = () => <p className="careful"><b aria-hidden>! </b>Do not include passwords.</p>

export function Problem({ children }: { children: ReactNode }) {
  return children ? <p className="problem" role="alert"><b aria-hidden>✕ </b>{children}</p> : null
}

/** A form that shows its own errors and cannot be sent twice at once. */
export function Form({ onSend, button, children, tone }: {
  onSend: () => Promise<unknown>; button: string; children?: ReactNode; tone?: 'stop'
}) {
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  async function send(e: FormEvent) {
    e.preventDefault()
    if (busy) return
    setBusy(true)
    setProblem('')
    try {
      await onSend()
    } catch (error) {
      setProblem(error instanceof Refused ? error.message : 'Something went wrong. Try again.')
    }
    setBusy(false)
  }
  return (
    <form onSubmit={send}>
      {children}
      <Problem>{problem}</Problem>
      <button className={tone} disabled={busy}>{busy ? 'One moment…' : button}</button>
    </form>
  )
}

export function Field({ label, hint, example, value, onChange, max, type = 'text', long, required, auto, focus }: {
  label: string; hint?: string; example?: string; value: string; onChange: (v: string) => void; max?: number; type?: string
  long?: boolean; required?: boolean; auto?: string; focus?: boolean
}) {
  const id = useId()
  const shared = {
    id, value, required, placeholder: example, maxLength: max, autoComplete: auto ?? 'off', autoFocus: focus,
    'aria-describedby': hint ? id + 'h' : undefined,
  }
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {hint && <small id={id + 'h'}>{hint}</small>}
      {long ? <textarea rows={2} {...shared} onChange={e => onChange(e.target.value)} />
        : <input type={type} {...shared} inputMode={type === 'password' && auto?.includes('one-time') ? 'numeric' : undefined}
            onChange={e => onChange(e.target.value)} />}
    </div>
  )
}

export function Copy({ text, label }: { text: string; label: string }) {
  const [said, setSaid] = useState('')
  async function copy() {
    try {
      await navigator.clipboard.writeText(text)
      setSaid('✓ Copied')
    } catch {
      setSaid('Select the text and press Ctrl+C')
    }
    setTimeout(() => setSaid(''), 3000)
  }
  return (
    <div className="copy">
      <pre tabIndex={0} aria-label={label}>{text}</pre>
      <div className="row"><button type="button" className="second" onClick={copy}>Copy</button><span role="status">{said}</span></div>
    </div>
  )
}
