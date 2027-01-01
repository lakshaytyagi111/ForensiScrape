import { useRef, useState } from 'react'
import type { FormEvent } from 'react'
import api from '../services/api'
import ConfirmDialog from './ConfirmDialog'
import { Button } from './ui/button'
import { Card, CardContent } from './ui/card'

export type ListState = { entries: number; ahmia: number; uploaded: number; updated_at: number | null; updating: boolean; problem: string | null; onion_refused: boolean }

const MAX_MB = 15 // the server takes 16, and the text grows a little on the way

/** The list of onion sites that are never opened: from Ahmia, from a file, or both */
export default function AbuseList({ list, onLoad, onChanged }: { list: ListState; onLoad: () => void; onChanged: () => Promise<unknown> }) {
  const [removing, setRemoving] = useState(false)
  const [removed, setRemoved] = useState('')
  const remove = async () => {
    const left: ListState = (await api.del('/api/admin/crawler/blocklist/upload')).data
    await onChanged()
    setRemoving(false)
    setRemoved(`The uploaded list is removed.${left.onion_refused ? ' No list is left, so no onion site is opened until you load one.' : ''}`)
  }
  const parts = [
    list.ahmia > 0 && `${list.ahmia.toLocaleString()} from Ahmia${list.updated_at ? `, loaded ${new Date(list.updated_at * 1000).toLocaleString()}` : ''}`,
    list.uploaded > 0 && `${list.uploaded.toLocaleString()} from an uploaded file`,
  ].filter(Boolean).join(' · ')
  return (
    <Card>
      <CardContent className="space-y-3 p-5 text-sm">
        <div className="flex flex-wrap items-center gap-x-6 gap-y-2">
          <h2 className="font-medium">Abuse sites</h2>
          <div className="min-w-0 flex-1 basis-60">
            <p>{list.entries > 0 ? `${list.entries.toLocaleString()} onion sites are never opened` : 'No list loaded yet. Load it before you scrape or crawl onion sites'}</p>
            {parts && <p className="text-xs text-muted-foreground">{parts}</p>}
          </div>
          {list.problem && <span className="text-danger">{list.problem}</span>}
          <Button size="sm" variant="secondary" aria-disabled={list.updating} onClick={() => { if (!list.updating) onLoad() }}>
            {list.updating ? 'Loading…' : 'Load the list from Ahmia'}
          </Button>
        </div>
        <details>
          <summary className="cursor-pointer text-muted-foreground">Upload a list of your own</summary>
          <Upload onUploaded={() => { setRemoved(''); return onChanged() }} />
        </details>
        {list.uploaded > 0 && <Button size="sm" variant="outline" onClick={() => setRemoving(true)}>Remove the uploaded list…</Button>}
        <p role="status" className="empty:hidden">{removed}</p>
        {removing && (
          <ConfirmDialog title="Remove the uploaded list?" action="Remove" busyText="Removing…" destructive onConfirm={remove} onClose={() => setRemoving(false)}>
            <p>
              Its {list.uploaded.toLocaleString()} entries are not blocked any more, except those that Ahmia lists too.
              {list.ahmia === 0 && <strong> No other list is loaded. The app then opens no onion site, or opens them unchecked, depending on your settings.</strong>}
            </p>
            <p>Pages that were hidden because of it stay hidden. The list from Ahmia stays.</p>
          </ConfirmDialog>
        )}
      </CardContent>
    </Card>
  )
}

function Upload({ onUploaded }: { onUploaded: () => Promise<unknown> }) {
  const [file, setFile] = useState<File | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)
  const field = useRef<HTMLInputElement>(null)

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (busy) return
    setMessage('')
    if (!file) return setError('Choose a file first')
    if (file.size > MAX_MB * 1024 * 1024) return setError(`This file is larger than ${MAX_MB} MB`)
    setError(null)
    setBusy(true)
    try {
      const { data } = await api.post('/api/admin/crawler/blocklist/upload', { text: await file.text() })
      setMessage(`Uploaded: ${data.uploaded.toLocaleString()} entries.`)
      setFile(null)
      if (field.current) field.current.value = ''
      await onUploaded()
    } catch (err) {
      setError((err as Error).message)
    }
    setBusy(false)
  }
  return (
    <form onSubmit={submit} className="mt-3 space-y-3">
      <label className="block space-y-1">
        <span className="block font-medium">Text file with the list</span>
        <input ref={field} type="file" accept=".txt,text/plain" aria-describedby="list-hint" className="block w-full rounded-md border border-input bg-background p-2"
          onChange={e => { setFile(e.target.files?.[0] ?? null); setError(null); setMessage('') }} />
      </label>
      <p id="list-hint" className="text-xs text-muted-foreground">
        One MD5 hash of an onion address per line, as Ahmia publishes it. Never readable addresses. It replaces the file uploaded before, not the
        list from Ahmia. Saved pages of these sites are hidden at once.
      </p>
      {error && <p role="alert" className="text-danger">{error}</p>}
      <div className="flex flex-wrap items-center gap-3">
        <Button size="sm" type="submit" aria-disabled={busy}>{busy ? 'Uploading…' : 'Upload'}</Button>
        <span role="status">{message}</span>
      </div>
    </form>
  )
}
