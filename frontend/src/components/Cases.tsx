import { useCallback, useEffect, useRef, useState } from 'react'
import { Download, Trash2 } from 'lucide-react'
import api from '../services/api'
import { askBeforeLeaving, mayLeave } from '../services/unsaved'
import { Answer, PageLink, type Reply } from './ChatTurn'
import LoadFailed from './LoadFailed'
import { Button } from './ui/button'
import { Input } from './ui/input'

type CaseRow = { id: number; title: string; closed: boolean; items: number }
type Item = { id: number; created_at: number } & (
  | { kind: 'answer'; content: Reply & { question: string } }
  | { kind: 'page'; content: { session_id: number; url: string; title: string | null } }
  | { kind: 'note'; content: { text: string } }
)
type Case = { id: number; title: string; notes: string; closed: boolean; items: Item[] }

const BASE = import.meta.env.VITE_API_URL || ''

export default function Cases() {
  const [rows, setRows] = useState<CaseRow[] | null>(null)
  const [open, setOpen] = useState<Case | null>(null)
  const [title, setTitle] = useState('')
  const [text, setText] = useState('')
  const [notes, setNotes] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [failed, setFailed] = useState<{ id: number | null; error: unknown } | null>(null) // what could not be loaded
  const [saving, setSaving] = useState(false)
  const wanted = useRef<number | null>(null) // the case to show
  const stored = useRef<{ id: number; notes: string } | null>(null) // the summary the server has
  const newest = useRef(0)
  const unsaved = open !== null && notes !== open.notes
  const lost = [unsaved && 'saving the case summary', text.trim() && 'adding the note'].filter(Boolean).join(' and ')

  const load = useCallback(async () => {
    const id = wanted.current
    const request = ++newest.current
    try {
      const list = (await api.get('/api/cases')).data
      const found: Case | null = id === null ? null : (await api.get(`/api/cases/${id}`)).data
      if (request !== newest.current) return // a later request knows more
      const before = stored.current
      stored.current = found && { id: found.id, notes: found.notes }
      setRows(list)
      setOpen(found)
      // The same case again: keep a summary that was typed and not saved yet
      setNotes(text => (found && found.id === before?.id && text !== before.notes ? text : found?.notes ?? ''))
      setFailed(null)
    } catch (e) {
      if (request !== newest.current) return
      wanted.current = stored.current?.id ?? null
      setFailed({ id, error: e })
    }
  }, [])
  useEffect(() => {
    const timer = setTimeout(load, 0)
    return () => clearTimeout(timer)
  }, [load])
  useEffect(() => (lost ? askBeforeLeaving(`Leave without ${lost}?`) : undefined), [lost])

  const act = async (change: () => Promise<unknown>) => {
    try {
      await change()
      setError(null)
      await load()
    } catch (e) {
      setError((e as Error).message)
    }
  }
  const show = (id: number | null) => {
    wanted.current = id
    load()
  }
  const close = () => {
    wanted.current = null
    stored.current = null
    setOpen(null)
    setNotes('')
    setText('')
    setError(null)
  }
  const leave = () => {
    if (!mayLeave()) return
    close()
    load()
  }
  const create = () => act(async () => {
    const { id } = (await api.post('/api/cases', { title })).data
    setTitle(now => (now === title ? '' : now))
    wanted.current ??= id // unless another case was opened meanwhile
  })
  const remove = (c: Case) => {
    if (window.confirm(`Delete the case "${c.title}" with everything in it? The saved pages stay.`)) {
      act(async () => {
        await api.del(`/api/cases/${c.id}`)
        if (wanted.current === c.id) close()
      })
    }
  }
  const saveNotes = async (id: number) => {
    setSaving(true)
    await act(async () => {
      await api.put(`/api/cases/${id}`, { notes })
      // `notes` is what was sent. Text typed since then stays, and stays unsaved
      if (stored.current?.id === id) stored.current = { id, notes }
      setOpen(c => (c?.id === id ? { ...c, notes } : c))
    })
    setSaving(false)
  }
  const addNote = (id: number) => act(async () => {
    await api.post(`/api/cases/${id}/items`, { note: text })
    setText(now => (now === text ? '' : now))
  })

  return (
    <div className="space-y-4 text-sm">
      {error && <p role="alert" className="text-danger">{error}</p>}
      {failed && <LoadFailed what={failed.id ? 'the case' : 'your cases'} error={failed.error} onRetry={() => show(failed.id)} />}
      {!open && (
        <>
          <p className="text-muted-foreground">A case collects answers, pages and notes. Other users and administrators cannot open it in the app. Its report can be read without this system.</p>
          <form className="flex gap-2" onSubmit={e => { e.preventDefault(); create() }}>
            <Input required maxLength={150} placeholder="Name of a new case" aria-label="Name of a new case" value={title} onChange={e => setTitle(e.target.value)} />
            <Button type="submit">Create</Button>
          </form>
          <ul className="divide-y">
            {rows?.map(c => (
              <li key={c.id}>
                <button className="w-full py-3 text-left" onClick={() => show(c.id)}>
                  <span className="font-medium break-words">{c.title}</span>
                  <span className="block text-xs text-muted-foreground">{c.items} entries{c.closed && ' · closed'}</span>
                </button>
              </li>
            ))}
          </ul>
          {!rows && !failed && <p className="text-muted-foreground">Loading…</p>}
          {rows?.length === 0 && <p className="italic text-muted-foreground">No cases yet.</p>}
        </>
      )}
      {open && (
        <>
          <button className="text-muted-foreground underline" onClick={leave}>All cases</button>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="mr-auto min-w-0 text-xl font-semibold [overflow-wrap:anywhere]">{open.title}</h1>
            <a className="inline-flex h-8 items-center gap-2 rounded-md bg-secondary px-3 text-xs" href={`${BASE}/api/cases/${open.id}/report`} download>
              <Download className="h-4 w-4" /> Report
            </a>
            <Button size="sm" variant="secondary" onClick={() => act(() => api.put(`/api/cases/${open.id}`, { closed: !open.closed }))}>
              {open.closed ? 'Open again' : 'Close'}
            </Button>
            <Button size="sm" variant="destructive" onClick={() => remove(open)}><Trash2 /> Delete</Button>
          </div>
          <div className="flex items-end gap-2">
            <textarea className="flex-1 rounded-md border border-input bg-background px-3 py-2" rows={3} maxLength={10000}
              aria-label="Case summary" placeholder="Summary of the case" value={notes} onChange={e => setNotes(e.target.value)} />
            <Button size="sm" variant="secondary" disabled={!unsaved || saving} onClick={() => saveNotes(open.id)}>{saving ? 'Saving…' : 'Save'}</Button>
          </div>
          <p role="status" className="text-xs text-muted-foreground">{unsaved && 'Unsaved changes'}</p>
          <ul className="space-y-4">
            {open.items.map(item => (
              <li key={item.id} className="space-y-2 rounded-md border p-4">
                <div className="flex items-center justify-between gap-2 text-xs text-muted-foreground">
                  <span className="capitalize">{item.kind} · {new Date(item.created_at * 1000).toLocaleString()}</span>
                  <button className="hover:text-danger" aria-label="Remove this entry" onClick={() => window.confirm('Remove this entry from the case?') && act(() => api.del(`/api/cases/${open.id}/items/${item.id}`))}>
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
                {item.kind === 'note' && <p className="whitespace-pre-wrap break-words">{item.content.text}</p>}
                {item.kind === 'page' && <PageLink id={item.content.session_id} url={item.content.url} title={item.content.title} />}
                {item.kind === 'answer' && (
                  <>
                    <p className="font-medium break-words">{item.content.question}</p>
                    <p className="text-xs text-muted-foreground">Written by a language model. A lead, not a finding.</p>
                    <Answer output={item.content} />
                  </>
                )}
              </li>
            ))}
          </ul>
          {!open.closed && (
            <form className="flex items-end gap-2" onSubmit={e => { e.preventDefault(); addNote(open.id) }}>
              <textarea className="flex-1 rounded-md border border-input bg-background px-3 py-2" required rows={2} maxLength={5000} aria-label="New note" placeholder="Add a note" value={text} onChange={e => setText(e.target.value)} />
              <Button size="sm" type="submit">Add</Button>
            </form>
          )}
        </>
      )}
    </div>
  )
}
