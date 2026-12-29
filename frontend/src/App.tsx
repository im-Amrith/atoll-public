import { useCallback, useEffect, useState } from 'react'

type Health = 'checking' | 'ok' | 'down'

export function App() {
  const [health, setHealth] = useState<Health>('checking')

  const check = useCallback(async (signal?: AbortSignal) => {
    setHealth('checking')
    try {
      const response = await fetch('/api/health', { signal })
      const body = response.ok ? await response.json() : null
      setHealth(body?.status === 'ok' ? 'ok' : 'down')
    } catch {
      if (!signal?.aborted) setHealth('down')
    }
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    void check(controller.signal)
    return () => controller.abort()
  }, [check])

  return (
    <main>
      <h1>Atoll</h1>
      <p>Atoll remembers what your team decided and keeps every AI working from it.</p>
      <div className={`health ${health}`} role="status">
        {health === 'checking' && '… Checking the server'}
        {health === 'ok' && '✓ The server is running'}
        {health === 'down' && '✕ The server is not answering. Run start.bat, then check again.'}
      </div>
      {health === 'down' && <button onClick={() => void check()}>Check again</button>}
      <p>Setup is done. There is nothing to use here yet.</p>
    </main>
  )
}
