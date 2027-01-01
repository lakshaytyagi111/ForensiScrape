import { useState } from 'react'
import api from '../services/api'
import AppLink from './AppLink'
import { Button } from './ui/button'

const DONE = { value: 'You get an alert when a new page has it.', site: 'You get an alert when a page of this site changed. Watching does not visit the site.' }

/** Place it in a wrapping flex row: the answer takes a line of its own */
export default function WatchButton({ kind, value, label = 'Watch' }: { kind: 'value' | 'site'; value: string; label?: string }) {
  const [state, setState] = useState<'idle' | 'busy' | 'done'>('idle')
  const [error, setError] = useState<string | null>(null)
  const watch = async () => {
    if (state !== 'idle') return
    setState('busy')
    setError(null)
    try {
      await api.post('/api/watches', { kind, value })
      setState('done')
    } catch (e) {
      setError((e as Error).message)
      setState('idle')
    }
  }
  return (
    <>
      <Button size="sm" variant="outline" className="shrink-0" aria-disabled={state !== 'idle'} onClick={watch}>{state === 'done' ? 'Watched' : label}</Button>
      <p role="status" className="order-last basis-full text-xs text-muted-foreground empty:hidden">
        {state === 'done' && <>{DONE[kind]} <AppLink className="underline" href="/watches">Your watches</AppLink></>}
      </p>
      {error && <p role="alert" className="order-last basis-full text-xs text-danger">{error}</p>}
    </>
  )
}
