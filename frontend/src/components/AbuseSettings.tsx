import { useState, type FormEvent } from 'react'
import { useLoad } from '../hooks/useLoad'
import api from '../services/api'
import AbuseList, { type ListState } from './AbuseList'
import LoadFailed from './LoadFailed'
import { Button } from './ui/button'
import { Card, CardContent } from './ui/card'

type Overview = { blocklist: ListState; settings: { stop_terms: string } }
const getOverview = async (): Promise<Overview> => (await api.get('/api/admin/crawler')).data

/** What is never opened or saved, by users and by the crawler. Two cards, because each is saved on its own */
export default function AbuseSettings() {
  const { data, error: failure, reload } = useLoad(getOverview, 4000)
  const [error, setError] = useState<string | null>(null)
  const load = async () => {
    setError(null)
    try {
      await api.post('/api/admin/crawler/blocklist')
      await reload()
    } catch (e) {
      setError((e as Error).message)
    }
  }
  if (!data) return failure !== null ? <LoadFailed what="the abuse list" error={failure} onRetry={reload} /> : <p className="text-sm text-muted-foreground">Loading…</p>
  return (
    <>
      {error && <p role="alert" className="text-sm text-danger">{error}</p>}
      <AbuseList list={data.blocklist} onLoad={load} onChanged={reload} />
      <StopTerms saved={data.settings.stop_terms} onSaved={reload} />
    </>
  )
}

function StopTerms({ saved, onSaved }: { saved: string; onSaved: () => Promise<unknown> }) {
  const [draft, setDraft] = useState(saved) // apart from the live value, which is loaded every few seconds
  const [message, setMessage] = useState('')
  const [error, setError] = useState<string | null>(null)
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setMessage('')
    setError(null)
    try {
      await api.put('/api/admin/crawler', { stop_terms: draft })
      await onSaved()
      setMessage('Saved')
    } catch (err) {
      setError((err as Error).message)
    }
  }
  return (
    <Card>
      <CardContent className="p-5">
        <form onSubmit={submit} className="space-y-3 text-sm">
          <h2 className="text-lg font-semibold">Stop terms</h2>
          <p className="text-muted-foreground">
            One per line. The crawler blocks a site with one of them in a title or heading and does not save the page. For users only the page is not saved,
            unless you switch that off below. <strong>The terms at the start are English only</strong>: add those of other languages.
          </p>
          <textarea aria-label="Stop terms, one per line" className="w-full rounded-md border border-input bg-background px-3 py-2" rows={4} maxLength={5000} value={draft}
            onChange={e => { setDraft(e.target.value); setMessage('') }} />
          <div className="flex flex-wrap items-center gap-3">
            <Button type="submit" size="sm">Save the terms</Button>
            <span role="status">{message}</span>
            {draft !== saved && !message && <span className="text-muted-foreground">Not saved yet</span>}
          </div>
          {error && <p role="alert" className="text-danger">{error}</p>}
        </form>
      </CardContent>
    </Card>
  )
}
