import { useCallback, useEffect, useRef, useState } from 'react'
import { Download, Trash2 } from 'lucide-react'
import api, { ApiError } from '../services/api'
import { askBeforeLeaving, mayLeave } from '../services/unsaved'
import { Answer, PageLink, type Reply } from './ChatTurn'
import ConfirmDialog from './ConfirmDialog'
import LoadFailed from './LoadFailed'
import { Button } from './ui/button'
import { Input } from './ui/input'

type CaseRow = { id: number; title: string; closed: boolean; hold_at: number | null; items: number }
type Item = { id: number; created_at: number } & (
  | { kind: 'answer'; content: Reply & { question: string } }
  | { kind: 'page'; content: { session_id: number; url: string; title: string | null } }
  | { kind: 'note'; content: { text: string } }
  | { kind: 'removed'; content: { text: string } } // it used a page that was hidden or deleted
)
type Case = { id: number; title: string; notes: string; closed: boolean; hold_at: number | null; hold_by: string | null; items: Item[] }

const time = (seconds: number) => new Date(seconds * 1000).toLocaleString()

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
  const [holding, setHolding] = useState<Case | null>(null) // the case the open dialog asks about
  const [justHeld, setJustHeld] = useState(0)
  const holdNote = useRef<HTMLParagraphElement>(null)
  useEffect(() => {
    if (justHeld) holdNote.current?.focus() // the button is gone
  }, [justHeld])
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
      // Put on hold in another tab, or by an administrator. What was typed stays
      const onHold = e instanceof ApiError && e.code === 'on_hold'
      setError(onHold ? 'This case is on hold now. Your change was not saved.' : (e as Error).message)
      if (onHold) await load()
    }
  }
  const askToHold = (c: Case) => {
    setError(unsaved ? 'Save or undo your changes to the summary first.' : null)
    if (!unsaved) setHolding(c)
  }
  const hold = async (id: number) => {
    await api.put(`/api/cases/${id}/hold`, { on: true })
    await load()
    setHolding(null)
    setJustHeld(n => n + 1)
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
                  <span className="block text-xs text-muted-foreground">{c.items} entries{c.closed && ' · closed'}{c.hold_at !== null && ' · on hold'}</span>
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
            <h1 className="mr-auto min-w-0 text-xl font-semibold [overflow-wrap:anywhere]">{open.title} <span className="text-sm font-normal text-muted-foreground">Case {open.id}</span></h1>
            <a className="inline-flex h-8 items-center gap-2 rounded-md bg-secondary px-3 text-xs" href={`${BASE}/api/cases/${open.id}/report`} download>
              <Download className="h-4 w-4" /> Report
            </a>
            <Button size="sm" variant="secondary" onClick={() => act(() => api.put(`/api/cases/${open.id}`, { closed: !open.closed }))}>
              {open.closed ? 'Open again' : 'Close'}
            </Button>
            {open.hold_at === null && <>
              <Button size="sm" variant="secondary" onClick={() => askToHold(open)}>Put on hold</Button>
              <Button size="sm" variant="destructive" onClick={() => remove(open)}><Trash2 /> Delete</Button>
            </>}
          </div>
          {open.hold_at !== null && (
            <p ref={holdNote} role="note" tabIndex={-1} className="rounded-md border border-yellow-500 p-3">
              <strong>On hold since {time(open.hold_at)}{open.hold_by && `, set by ${open.hold_by}`}.</strong> Nothing can be changed or removed. {open.closed ? 'If you open the case again, you can add entries.' : 'You can add entries.'} To
              lift the hold, ask an administrator and give them the case number: {open.id}.
            </p>
          )}
          {open.hold_at !== null && (
            <div className="space-y-1">
              <h2 className="font-medium">Summary</h2>
              <p className="whitespace-pre-wrap break-words">{open.notes || 'None'}</p>
            </div>
          )}
          {open.hold_at !== null && unsaved && (
            <div className="space-y-2">
              <textarea readOnly className="w-full rounded-md border border-input bg-background px-3 py-2" rows={3} aria-label="Your summary, not saved" value={notes} />
              <p className="text-xs text-muted-foreground">Your text was not saved. Copy it, or add it as a note.</p>
              <Button size="sm" variant="secondary" onClick={() => setNotes(open.notes)}>Discard my text</Button>
            </div>
          )}
          {open.hold_at === null && <div className="flex items-end gap-2">
            <textarea className="flex-1 rounded-md border border-input bg-background px-3 py-2" rows={3} maxLength={10000}
              aria-label="Case summary" placeholder="Summary of the case" value={notes} onChange={e => setNotes(e.target.value)} />
            <Button size="sm" variant="secondary" disabled={!unsaved || saving} onClick={() => saveNotes(open.id)}>{saving ? 'Saving…' : 'Save'}</Button>
          </div>}
          <p role="status" className="text-xs text-muted-foreground">{unsaved && 'Unsaved changes'}</p>
          <ul className="space-y-4">
            {open.items.map(item => (
              <li key={item.id} className="space-y-2 rounded-md border p-4">
                <div className="flex items-center justify-between gap-2 text-xs text-muted-foreground">
                  <span className="capitalize">{item.kind} · {new Date(item.created_at * 1000).toLocaleString()}</span>
                  {open.hold_at === null && <button className="hover:text-danger" aria-label="Remove this entry" onClick={() => window.confirm('Remove this entry from the case?') && act(() => api.del(`/api/cases/${open.id}/items/${item.id}`))}>
                    <Trash2 className="h-4 w-4" />
                  </button>}
                </div>
                {item.kind === 'note' && <p className="whitespace-pre-wrap break-words">{item.content.text}</p>}
                {item.kind === 'removed' && <p className="italic text-muted-foreground">{item.content.text}. Its content cannot be shown.</p>}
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
      {holding && (
        <ConfirmDialog title="Put this case on hold?" action="Put on hold" busyText="Saving…" onConfirm={() => hold(holding.id)} onClose={() => setHolding(null)}>
          <p>
            Use this when the case must be preserved, for example for a court. Title, summary and entries can then not be changed or removed, and the
            case and its saved pages cannot be deleted. The pages can still be hidden. You can still add
            entries. <strong>Only an administrator can lift the hold.</strong>
          </p>
          <p>This is not a forensic seal: whoever runs the server can still change its data.</p>
        </ConfirmDialog>
      )}
    </div>
  )
}
