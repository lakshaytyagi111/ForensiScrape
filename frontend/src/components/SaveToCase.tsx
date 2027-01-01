import { useState } from 'react'
import { FolderPlus } from 'lucide-react'
import api, { ApiError } from '../services/api'
import AppLink from './AppLink'
import { Button } from './ui/button'
import { Input } from './ui/input'

type CaseRow = { id: number; title: string; closed: boolean }

/** A button that opens a list of cases. Place it in a wrapping flex row: the list takes a line of its own */
export default function SaveToCase({ item, onSaved }: { item: { run_id: number } | { session_id: number }; onSaved?: () => void }) {
  const [cases, setCases] = useState<CaseRow[] | null>(null)
  const [title, setTitle] = useState('')
  const [message, setMessage] = useState<string | null>(null)
  const [saved, setSaved] = useState<{ id: number; title: string } | null>(null)
  const [busy, setBusy] = useState(false)

  const run = async (change: () => Promise<void>) => {
    setBusy(true)
    setMessage(null)
    setSaved(null)
    try {
      await change()
    } catch (e) {
      const notMine = 'session_id' in item && e instanceof ApiError && e.status === 404
      setMessage(notMine ? 'Only your own saved pages can be added. Open the page and add it to them first.' : (e as Error).message)
    }
    setBusy(false)
  }
  const choose = () => run(async () => {
    const all: CaseRow[] = (await api.get('/api/cases')).data
    setCases(all.filter(c => !c.closed))
  })
  const save = async (id: number, name: string) => {
    await api.post(`/api/cases/${id}/items`, item)
    setSaved({ id, title: name })
    setCases(null)
    setTitle('')
    onSaved?.()
  }
  const saveToNew = async () => {
    const { id } = (await api.post('/api/cases', { title })).data
    try {
      await save(id, title)
    } catch (e) {
      // Refused, so do not leave the new case behind empty
      if (e instanceof ApiError && e.status >= 400 && e.status < 500) await api.del(`/api/cases/${id}`).catch(() => {})
      throw e
    }
  }

  return (
    <>
      <Button size="sm" variant="secondary" disabled={busy} aria-expanded={cases !== null} onClick={() => (cases ? setCases(null) : choose())}>
        <FolderPlus /> Save to case
      </Button>
      {cases && (
        <div className="order-last flex min-w-0 basis-full flex-wrap items-center gap-2 rounded-md border p-3">
          {cases.map(c => (
            <Button key={c.id} size="sm" variant="secondary" className="h-auto min-h-8 max-w-full whitespace-normal py-1 [overflow-wrap:anywhere]"
              disabled={busy} onClick={() => run(() => save(c.id, c.title))}>
              {c.title}
            </Button>
          ))}
          <form className="flex min-w-0 gap-2" onSubmit={e => { e.preventDefault(); run(saveToNew) }}>
            <Input className="h-8 w-52 min-w-0" required maxLength={150} placeholder="New case" aria-label="Name of the new case" value={title} onChange={e => setTitle(e.target.value)} />
            <Button size="sm" type="submit" disabled={busy}>Save</Button>
          </form>
        </div>
      )}
      {saved && (
        <p role="status" className="order-last basis-full break-words text-xs text-muted-foreground">
          Saved to {saved.title}. <AppLink className="underline" href={`/cases/${saved.id}`}>Open the case</AppLink>
        </p>
      )}
      {message && <p role="status" className="order-last basis-full break-words text-xs text-muted-foreground">{message}</p>}
    </>
  )
}
