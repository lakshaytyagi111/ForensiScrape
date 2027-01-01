import { useEffect, useRef, useState } from 'react'
import { Trash2 } from 'lucide-react'
import { useLoad } from '../hooks/useLoad'
import api from '../services/api'
import { refreshAlerts } from '../services/alerts'
import { timeText } from '../services/time'
import { PageLink } from '../components/ChatTurn'
import LoadFailed from '../components/LoadFailed'
import { Button } from '../components/ui/button'
import { Input } from '../components/ui/input'

type Watch = { id: number; kind: string; value: string }
type Alert = Watch & { session_id: number; detail: string; seen: number; created_at: number; url: string; title: string | null }

const KINDS: Record<string, string> = { word: 'Word or phrase', value: 'Wallet or contact', site: 'Site' }

const getWatches = async (): Promise<{ watches: Watch[]; alerts: Alert[] }> => (await api.get('/api/watches')).data

export default function Watches() {
  const { data, error: failure, reload } = useLoad(getWatches)
  const marked = useRef(false)
  const [kind, setKind] = useState('word')
  const [value, setValue] = useState('')
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    // New alerts stay highlighted on this visit, but count as seen from now on. Only once they were really shown
    if (!data || marked.current) return
    marked.current = true
    api.post('/api/watches/seen').then(refreshAlerts).catch(() => {})
  }, [data])

  const act = async (change: () => Promise<unknown>) => {
    try {
      await change()
      setError(null)
      await reload()
    } catch (e) {
      setError((e as Error).message)
    }
  }
  return (
    <div className="space-y-4 text-sm">
      <h1 className="text-2xl font-semibold">Watches</h1>
      <p className="text-muted-foreground">
        You get an alert when a page saved for you from now on has a watched word, wallet or contact, or when a watched site changed.
        Watching does not visit any site by itself.
      </p>
      <form className="flex flex-wrap gap-2" onSubmit={e => { e.preventDefault(); act(async () => { await api.post('/api/watches', { kind, value }); setValue(now => (now === value ? '' : now)) }) }}>
        <select className="rounded-md border border-input bg-background px-3" aria-label="What to watch" value={kind} onChange={e => setKind(e.target.value)}>
          {Object.entries(KINDS).map(([k, label]) => <option key={k} value={k}>{label}</option>)}
        </select>
        <Input className="min-w-40 flex-1" required maxLength={190} aria-label="Value to watch" value={value} onChange={e => setValue(e.target.value)} />
        <Button type="submit">Watch</Button>
      </form>
      {error && <p role="alert" className="text-danger">{error}</p>}
      {failure !== null && <LoadFailed what="your watches" error={failure} onRetry={reload} />}
      {!data && failure === null && <p className="text-muted-foreground">Loading…</p>}
      {data?.watches.length === 0 && <p className="italic text-muted-foreground">You watch nothing yet. Press Watch beside a wallet or contact on a saved page, or enter it above.</p>}
      <ul className="flex flex-wrap gap-2">
        {data?.watches.map(w => (
          <li key={w.id} className="flex max-w-full items-center gap-2 rounded-md border px-3 py-1">
            <span className="truncate" title={w.value}>{KINDS[w.kind]}: {w.value}</span>
            <button aria-label={`Stop watching ${w.value}`} className="hover:text-danger" onClick={() => act(() => api.del(`/api/watches/${w.id}`))}><Trash2 className="h-4 w-4" /></button>
          </li>
        ))}
      </ul>
      {data && <h2 className="text-lg font-semibold">Results</h2>}
      {data?.alerts.length === 100 && <p className="text-muted-foreground">The newest 100 are shown.</p>}
      {data?.alerts.length === 0 && <p className="italic text-muted-foreground">Nothing yet.</p>}
      <ul className="divide-y">
        {data?.alerts.map(a => (
          <li key={a.id} className="space-y-1 py-3">
            <p className="break-words">{!a.seen && <b>New: </b>}{a.value}</p>
            <p className="break-words text-muted-foreground">{a.detail}</p>
            <PageLink id={a.session_id} url={a.url} title={a.title} />
            <span className="block text-xs text-muted-foreground">{timeText(a.created_at)}</span>
          </li>
        ))}
      </ul>
    </div>
  )
}
