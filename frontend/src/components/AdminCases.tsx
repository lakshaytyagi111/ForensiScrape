import { useCallback, useEffect, useRef, useState } from 'react'
import { useLoad } from '../hooks/useLoad'
import ErrorPage from '../pages/ErrorPage'
import api, { ApiError } from '../services/api'
import ConfirmDialog from './ConfirmDialog'
import LoadFailed from './LoadFailed'
import TextField from './TextField'
import { Button } from './ui/button'
import { Card, CardContent } from './ui/card'

/** The server never sends a title or content of a case */
type CaseRow = { id: number; owner: string | null; created_at: number; hold_at: number | null; hold_by: string | null }

const PER_PAGE = 50
const time = (seconds: number) => new Date(seconds * 1000).toLocaleString()

export default function AdminCases() {
  const [held, setHeld] = useState(false)
  const [start, setStart] = useState(0)
  const [text, setText] = useState('')
  const [search, setSearch] = useState('') // what the list is for
  const load = useCallback(
    async (): Promise<{ cases: CaseRow[]; more: boolean }> => (await api.get(`/api/admin/cases?held=${held ? 1 : 0}&offset=${start}&q=${encodeURIComponent(search)}`)).data, [held, start, search])
  const { data, error: failure, reload } = useLoad(load)
  const [asking, setAsking] = useState<CaseRow | null>(null)
  const [message, setMessage] = useState('')
  const [done, setDone] = useState(0)
  const heading = useRef<HTMLHeadingElement>(null)
  useEffect(() => {
    if (done) heading.current?.focus()
  }, [done])

  if (failure instanceof ApiError && [401, 403].includes(failure.status)) return <ErrorPage error={failure} />

  const show = (onlyHeld: boolean, from = 0) => {
    setHeld(onlyHeld)
    setStart(from)
    setMessage('')
  }
  const change = async ({ id, hold_at }: CaseRow) => {
    await api.put(`/api/admin/cases/${id}/hold`, { on: hold_at === null })
    setMessage(hold_at === null ? `Case ${id} is on hold.` : `The hold of case ${id} is lifted.`)
    if (held && start > 0) setStart(0) // this page of the list may be empty now
    else await reload()
    setAsking(null)
    setDone(n => n + 1)
  }
  const owner = asking?.owner ?? 'a deleted user'
  return (
    <Card>
      <CardContent className="space-y-4 p-5 text-sm">
        <div className="flex flex-wrap items-center gap-3">
          <h2 ref={heading} tabIndex={-1} className="text-lg font-semibold outline-none">{held ? 'Cases on hold' : 'All cases'}</h2>
          <label className="flex items-center gap-2 sm:ml-auto">
            Show
            <select value={held ? 'held' : 'all'} onChange={e => show(e.target.value === 'held')} className="rounded-md border border-input bg-background px-3 py-1.5">
              <option value="all">All cases</option>
              <option value="held">On hold</option>
            </select>
          </label>
        </div>
        <p className="text-muted-foreground">
          Case numbers and owners only. You cannot see titles or content. A hold protects a case and its saved pages from being changed or
          deleted. The pages can still be hidden.
        </p>
        <form role="search" className="flex flex-wrap items-end gap-2" onSubmit={e => { e.preventDefault(); setSearch(text.trim()); show(held) }}>
          <div className="min-w-0 flex-1 basis-48"><TextField label="Case number or owner" autoComplete="off" spellCheck={false} maxLength={18} value={text} onChange={setText} /></div>
          <Button type="submit" variant="secondary">Show</Button>
          {search && <Button type="button" variant="outline" onClick={() => { setText(''); setSearch(''); show(held) }}>All</Button>}
        </form>
        <p role="status" className="empty:hidden">{message}</p>
        {failure !== null && <LoadFailed what="the cases" error={failure} onRetry={reload} />}
        {!data && failure === null && <p className="text-muted-foreground">Loading…</p>}
        {data?.cases.length === 0 && <p className="italic text-muted-foreground">{search ? 'No case matches.' : held ? 'No case is on hold.' : 'No cases yet.'}</p>}
        <ul className="divide-y">
          {data?.cases.map(row => (
            <li key={row.id} data-case={row.id} className="flex flex-wrap items-center gap-3 py-4">
              <div className="mr-auto min-w-0 space-y-1">
                <p><span className="font-medium">Case {row.id}</span> · {row.owner ?? 'deleted user'} · created {new Date(row.created_at * 1000).toLocaleDateString()}</p>
                <p className="text-xs text-muted-foreground">{row.hold_at === null ? 'Not on hold' : `On hold since ${time(row.hold_at)}${row.hold_by ? `, set by ${row.hold_by}` : ''}`}</p>
              </div>
              <Button size="sm" variant="outline" onClick={() => { setMessage(''); setAsking(row) }}>
                {row.hold_at === null ? 'Put on hold' : 'Lift hold'}<span className="sr-only">: case {row.id}</span>
              </Button>
            </li>
          ))}
        </ul>
        {(start > 0 || data?.more) && (
          <div className="flex gap-2">
            {start > 0 && <Button size="sm" variant="secondary" onClick={() => { show(held, start - PER_PAGE); setDone(n => n + 1) }}>Newer</Button>}
            {data?.more && <Button size="sm" variant="secondary" onClick={() => { show(held, start + PER_PAGE); setDone(n => n + 1) }}>Older</Button>}
          </div>
        )}
      </CardContent>

      {asking && (asking.hold_at === null ? (
        <ConfirmDialog title={`Put case ${asking.id} on hold?`} action="Put on hold" busyText="Saving…" onConfirm={() => change(asking)} onClose={() => setAsking(null)}>
          <p>It belongs to {owner}. They can then only add to it, and only an administrator can lift the hold.</p>
        </ConfirmDialog>
      ) : (
        <ConfirmDialog title={`Lift the hold of case ${asking.id}?`} action="Lift hold" busyText="Saving…" destructive onConfirm={() => change(asking)} onClose={() => setAsking(null)}>
          <p>
            It belongs to {owner}. They can then change and delete it, and its hidden pages can be deleted for good. Lift it only if nobody has
            to preserve it any more.
          </p>
        </ConfirmDialog>
      ))}
    </Card>
  )
}
