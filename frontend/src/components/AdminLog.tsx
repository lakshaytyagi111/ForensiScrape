import { useCallback, useEffect, useRef, useState } from 'react'
import { useLoad } from '../hooks/useLoad'
import ErrorPage from '../pages/ErrorPage'
import api, { ApiError } from '../services/api'
import LoadFailed from './LoadFailed'
import { Button } from './ui/button'
import { Card, CardContent } from './ui/card'

type Entry = { id: number; at: number; who: string; area: string; action: string }
type Part = { entries: Entry[]; more: boolean }

const AREAS: Record<string, string> = { users: 'Users', settings: 'Settings', crawler: 'Crawler', agents: 'Agents', pages: 'Pages', cases: 'Cases' }
const getPart = async (area: string, before?: number): Promise<Part> =>
  (await api.get(`/api/admin/log?area=${area}${before ? `&before=${before}` : ''}`)).data

/** ?area=crawler shows that part */
export default function AdminLog() {
  const [area, setArea] = useState(() => Object.keys(AREAS).find(key => key === new URLSearchParams(window.location.search).get('area')) ?? '')
  return (
    <Card>
      <CardContent className="space-y-4 p-5 text-sm">
        <div className="flex flex-wrap items-center gap-3">
          <h2 className="text-lg font-semibold">What was changed</h2>
          <label className="flex items-center gap-2 sm:ml-auto">
            Show
            <select value={area} onChange={e => setArea(e.target.value)} className="rounded-md border border-input bg-background px-3 py-1.5">
              <option value="">Everything</option>
              {Object.entries(AREAS).map(([key, name]) => <option key={key} value={key}>{name}</option>)}
            </select>
          </label>
        </div>
        <Entries key={area} area={area} />
      </CardContent>
    </Card>
  )
}

function Entries({ area }: { area: string }) {
  const load = useCallback(() => getPart(area), [area])
  const { data: newest, error: failure, reload } = useLoad(load)
  const [older, setOlder] = useState<Part | null>(null)
  const [error, setError] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)
  const [focusId, setFocusId] = useState<number | null>(null)
  const list = useRef<HTMLUListElement>(null)
  // The button moves down or disappears, so the focus goes to the first of the new entries
  useEffect(() => {
    if (focusId) list.current?.querySelector<HTMLElement>(`[data-id="${focusId}"]`)?.focus()
  }, [focusId])

  if (failure instanceof ApiError && [401, 403].includes(failure.status)) return <ErrorPage error={failure} />
  if (failure !== null) return <LoadFailed what="the log" error={failure} onRetry={reload} />
  if (!newest) return <p className="text-muted-foreground">Loading…</p>

  const entries = [...newest.entries, ...(older?.entries ?? [])]
  const more = (older ?? newest).more
  const loadOlder = async () => {
    if (busy) return
    setBusy(true)
    setError(null)
    try {
      const part = await getPart(area, entries[entries.length - 1].id)
      setOlder({ entries: [...(older?.entries ?? []), ...part.entries], more: part.more })
      setFocusId(part.entries[0]?.id ?? null)
    } catch (e) {
      setError(e)
    }
    setBusy(false)
  }
  if (entries.length === 0) return <p className="italic text-muted-foreground">Nothing yet.</p>
  return (
    <>
      <ul ref={list} className="divide-y">
        {entries.map(entry => (
          <li key={entry.id} data-id={entry.id} tabIndex={-1} className="py-2">
            <p className="text-xs text-muted-foreground">{new Date(entry.at * 1000).toLocaleString()} · {entry.who} · {AREAS[entry.area] ?? entry.area}</p>
            <p className="break-words">{entry.action}</p>
          </li>
        ))}
      </ul>
      {error !== null && <LoadFailed what="older entries" error={error} onRetry={loadOlder} />}
      {more && error === null && <Button size="sm" variant="secondary" aria-disabled={busy} onClick={loadOlder}>{busy ? 'Loading…' : 'Show older entries'}</Button>}
    </>
  )
}
