import { useCallback, useEffect, useRef, useState } from 'react'
import { Download, Trash2 } from 'lucide-react'
import AppLink from '../components/AppLink'
import { Answer, PageLink, type Reply } from '../components/ChatTurn'
import ConfirmDialog from '../components/ConfirmDialog'
import LoadFailed from '../components/LoadFailed'
import { Button } from '../components/ui/button'
import { Input } from '../components/ui/input'
import { useLoad } from '../hooks/useLoad'
import api, { ApiError, saveFile } from '../services/api'
import { go, goInstead } from '../services/navigate'
import { numberIn } from '../services/routes'
import { askBeforeLeaving, forgetUnsaved } from '../services/unsaved'
import ErrorPage from './ErrorPage'

type CaseRow = { id: number; title: string; closed: boolean; hold_at: number | null; items: number }
type Item = { id: number; created_at: number } & (
  | { kind: 'answer'; content: Reply & { question: string } }
  | { kind: 'page'; content: { session_id: number; url: string; title: string | null } }
  | { kind: 'note'; content: { text: string } }
  | { kind: 'removed'; content: { text: string } } // it used a page that was hidden or deleted
)
type Case = { id: number; title: string; notes: string; closed: boolean; hold_at: number | null; hold_by: string | null; items: Item[] }

const time = (seconds: number) => new Date(seconds * 1000).toLocaleString()


export default function Cases({ path }: { path: string }) {
  const id = numberIn(path, 'cases')
  if (id === null) return path === '/cases' ? <List /> : <ErrorPage error={404} />
  return <OpenCase key={id} id={id} />
}

const getCases = async (): Promise<CaseRow[]> => (await api.get('/api/cases')).data

function List() {
  const { data: rows, error: failure, reload } = useLoad(getCases)
  const [title, setTitle] = useState('')
  const [error, setError] = useState<string | null>(null)
  const create = async () => {
    setError(null)
    try {
      go(`/cases/${(await api.post('/api/cases', { title })).data.id}`)
    } catch (e) {
      setError((e as Error).message)
    }
  }
  return (
    <div className="space-y-4 text-sm">
      <h1 className="text-2xl font-semibold">Cases</h1>
      <p className="text-muted-foreground">A case collects answers, pages and notes. Other users and administrators cannot open it in the app. Its report can be read without this system.</p>
      <form className="flex gap-2" onSubmit={e => { e.preventDefault(); create() }}>
        <Input required maxLength={150} placeholder="Name of a new case" aria-label="Name of a new case" value={title} onChange={e => setTitle(e.target.value)} />
        <Button type="submit">Create</Button>
      </form>
      {error && <p role="alert" className="text-danger">{error}</p>}
      {failure !== null && <LoadFailed what="your cases" error={failure} onRetry={reload} />}
      {!rows && failure === null && <p className="text-muted-foreground">Loading…</p>}
      {rows?.length === 0 && <p className="italic text-muted-foreground">No cases yet. Create one above, or press Save to case on a saved page.</p>}
      <ul className="divide-y">
        {rows?.map(c => (
          <li key={c.id}>
            <AppLink className="block py-3" href={`/cases/${c.id}`}>
              <span className="font-medium break-words">{c.title}</span>
              <span className="block text-xs text-muted-foreground">{c.items === 1 ? '1 entry' : `${c.items} entries`}{c.closed && ' · closed'}{c.hold_at !== null && ' · on hold'}</span>
            </AppLink>
          </li>
        ))}
      </ul>
    </div>
  )
}

function OpenCase({ id }: { id: number }) {
  const [open, setOpen] = useState<Case | null>(null)
  const [text, setText] = useState('')
  const [notes, setNotes] = useState('')
  const [name, setName] = useState<string | null>(null) // while the case is being renamed
  const [error, setError] = useState<string | null>(null)
  const [failure, setFailure] = useState<unknown>(null)
  const [saving, setSaving] = useState(false)
  const [reporting, setReporting] = useState(false)
  const [holding, setHolding] = useState(false)
  const [justHeld, setJustHeld] = useState(0)
  const holdNote = useRef<HTMLParagraphElement>(null)
  useEffect(() => {
    if (justHeld) holdNote.current?.focus() // the button is gone
  }, [justHeld])
  const stored = useRef<string | null>(null) // the summary the server has
  const newest = useRef(0)
  const unsaved = open !== null && notes !== open.notes
  const lost = [unsaved && 'saving the case summary', text.trim() && 'adding the note'].filter(Boolean).join(' and ')

  const load = useCallback(async () => {
    const request = ++newest.current
    try {
      const found: Case = (await api.get(`/api/cases/${id}`)).data
      if (request !== newest.current) return // a later request knows more
      const before = stored.current
      stored.current = found.notes
      setOpen(found)
      // Keep a summary that was typed and not saved yet
      setNotes(typed => (before !== null && typed !== before ? typed : found.notes))
      setFailure(null)
    } catch (e) {
      if (request === newest.current) setFailure(e)
    }
  }, [id])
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
  const askToHold = () => {
    setError(unsaved ? 'Save or undo your changes to the summary first.' : null)
    if (!unsaved) setHolding(true)
  }
  const hold = async () => {
    await api.put(`/api/cases/${id}/hold`, { on: true })
    await load()
    setHolding(false)
    setJustHeld(n => n + 1)
  }
  const remove = async (c: Case) => {
    if (!window.confirm(`Delete the case "${c.title}" with everything in it? The saved pages stay.`)) return
    try {
      await api.del(`/api/cases/${id}`)
    } catch (e) {
      setError((e as Error).message)
      return load()
    }
    forgetUnsaved()
    goInstead('/cases')
  }
  const saveNotes = async () => {
    setSaving(true)
    await act(async () => {
      await api.put(`/api/cases/${id}`, { notes })
      stored.current = notes // what was sent. Text typed since then stays, and stays unsaved
      setOpen(c => c && { ...c, notes })
    })
    setSaving(false)
  }
  const rename = () => act(async () => {
    await api.put(`/api/cases/${id}`, { title: name })
    setName(null)
  })
  const addNote = () => act(async () => {
    await api.post(`/api/cases/${id}/items`, { note: text })
    setText(now => (now === text ? '' : now))
  })
  const report = async () => {
    if (reporting) return
    setReporting(true)
    setError(null)
    try {
      await saveFile(`/api/cases/${id}/report`, `case-${id}.html`)
    } catch (e) {
      setError(`The report could not be made: ${(e as Error).message}`)
    }
    setReporting(false)
  }

  if (failure instanceof ApiError && failure.status === 404) return <ErrorPage error={404} text="It does not exist, or it is not yours." />
  if (!open) return failure !== null ? <LoadFailed what="the case" error={failure} onRetry={load} /> : <p className="text-sm text-muted-foreground">Loading…</p>
  return (
    <div className="space-y-4 text-sm">
      {error && <p role="alert" className="text-danger">{error}</p>}
      {failure !== null && <LoadFailed what="the case" error={failure} onRetry={load} />}
          <AppLink className="text-muted-foreground underline" href="/cases">All cases</AppLink>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="mr-auto min-w-0 text-xl font-semibold [overflow-wrap:anywhere]">{open.title} <span className="text-sm font-normal text-muted-foreground">Case {open.id}</span></h1>
            <Button size="sm" variant="secondary" aria-disabled={reporting} onClick={report}><Download /> {reporting ? 'Making the report…' : 'Report'}</Button>
            {open.hold_at === null && name === null && <Button size="sm" variant="secondary" onClick={() => setName(open.title)}>Rename</Button>}
            <Button size="sm" variant="secondary" onClick={() => act(() => api.put(`/api/cases/${open.id}`, { closed: !open.closed }))}>
              {open.closed ? 'Open again' : 'Close'}
            </Button>
            {open.hold_at === null && <>
              <Button size="sm" variant="secondary" onClick={askToHold}>Put on hold</Button>
              <Button size="sm" variant="destructive" onClick={() => remove(open)}><Trash2 /> Delete</Button>
            </>}
          </div>
          {name !== null && open.hold_at === null && (
            <form className="flex flex-wrap items-center gap-2" onSubmit={e => { e.preventDefault(); rename() }}>
              <Input className="min-w-40 flex-1" autoFocus required maxLength={150} aria-label="New name of the case" value={name} onChange={e => setName(e.target.value)} />
              <Button size="sm" type="submit">Save the name</Button>
              <Button size="sm" type="button" variant="secondary" onClick={() => setName(null)}>Cancel</Button>
            </form>
          )}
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
            <Button size="sm" variant="secondary" disabled={!unsaved || saving} onClick={saveNotes}>{saving ? 'Saving…' : 'Save'}</Button>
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
            <form className="flex items-end gap-2" onSubmit={e => { e.preventDefault(); addNote() }}>
              <textarea className="flex-1 rounded-md border border-input bg-background px-3 py-2" required rows={2} maxLength={5000} aria-label="New note" placeholder="Add a note" value={text} onChange={e => setText(e.target.value)} />
              <Button size="sm" type="submit">Add</Button>
            </form>
          )}
      {holding && (
        <ConfirmDialog title="Put this case on hold?" action="Put on hold" busyText="Saving…" onConfirm={hold} onClose={() => setHolding(false)}>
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
