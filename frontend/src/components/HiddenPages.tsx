import { useCallback, useEffect, useRef, useState } from 'react'
import { useLoad } from '../hooks/useLoad'
import ErrorPage from '../pages/ErrorPage'
import { refreshAlerts } from '../services/alerts'
import api, { ApiError } from '../services/api'
import { changedText, decisionText, deletePages, FILTERS, getRemoved, hidePages, notRestoredText, pagesText, PER_PAGE, reasonText } from '../services/removedPages'
import type { Deletion, Filter, RemovedPage } from '../services/removedPages'
import AppLink from './AppLink'
import ConfirmDialog from './ConfirmDialog'
import DeletePages from './DeletePages'
import LoadFailed from './LoadFailed'
import { Button } from './ui/button'
import { Card, CardContent } from './ui/card'

const time = (seconds: number) => new Date(seconds * 1000).toLocaleString()

/** Never show a title, a full address or content here: administrators decide without having to look at the page */
export default function HiddenPages() {
  const [filter, setFilter] = useState<Filter>('waiting')
  const [start, setStart] = useState(0)
  const load = useCallback(() => getRemoved(filter, start), [filter, start])
  const { data, error: failure, reload } = useLoad(load)
  const [selected, setSelected] = useState<number[]>([])
  const [restoring, setRestoring] = useState<RemovedPage | null>(null)
  const [deleting, setDeleting] = useState<{ ids: number[]; first: Deletion } | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [message, setMessage] = useState('')
  const [done, setDone] = useState(0) // counts what moves the focus: the button that was pressed is gone
  const busy = useRef(false)
  const heading = useRef<HTMLHeadingElement>(null)
  useEffect(() => {
    if (done) heading.current?.focus()
  }, [done])

  if (failure instanceof ApiError && [401, 403].includes(failure.status)) return <ErrorPage error={failure} />

  const pages = data?.pages ?? []
  // Never act on a page that is not visible any more
  const chosen = selected.filter(id => pages.some(page => page.id === id))
  const heldChosen = chosen.filter(id => pages.some(page => page.id === id && page.on_hold))
  const canSelect = filter === 'waiting' || filter === 'hidden'

  const show = (next: Filter, from = 0) => {
    setFilter(next)
    setStart(from)
    setSelected([])
    setError(null)
    setMessage('')
  }
  const finish = async (text: string) => {
    setSelected([])
    setError(null)
    setMessage(text)
    refreshAlerts()
    if (start > 0) setStart(0) // the page of the list may be empty now
    else await reload()
    setDone(n => n + 1)
  }
  /** Nothing was changed, and the list may be the reason for it */
  const refused = async (e: unknown) => {
    const { message: why, code } = e as ApiError
    setMessage('')
    setError(code === 'changed' ? `Nothing was changed. ${why}. The list is up to date now.` : code === 'on_hold' ? `Nothing was deleted. ${why}. Lift the hold first, or remove them from your selection.` : why)
    await reload()
  }
  /** For buttons without a dialog */
  const run = async (change: () => Promise<unknown>) => {
    if (busy.current) return
    busy.current = true
    try {
      await change()
    } catch (e) {
      await refused(e)
    }
    busy.current = false
  }
  const hide = (ids: number[], one: string, many: string) => run(async () => {
    await finish(changedText(ids, await hidePages(pages.filter(page => ids.includes(page.id))), one, many))
  })
  const keepHidden = (ids: number[]) => hide(ids, 'stays hidden', 'stay hidden')
  const restore = async ({ id }: RemovedPage) => {
    try {
      const { changed } = (await api.post('/api/admin/removed/restore', { ids: [id] })).data
      setRestoring(null)
      await finish(changed ? changedText([id], changed, 'is visible again', '')
        : `Another administrator has already decided about page ${id}. The list is up to date now.`)
    } catch (e) {
      if (!(e instanceof ApiError) || e.code !== 'site_blocked') throw e
      throw new Error(notRestoredText(id, (e.data as { reasons?: Record<string, string> }).reasons?.[id]), { cause: e })
    }
  }
  const deleted = async (count: number) => {
    setDeleting(null)
    await finish(count
      ? `${pagesText(count)} ${count === 1 ? 'is' : 'are'} being deleted. This runs in the background, a few at a time. You can close this page.`
      : 'The deletion of these pages was ordered before.')
  }
  const askToDelete = (ids: number[]) => run(async () => {
    setError(null)
    setMessage('')
    const answer = await deletePages(ids)
    if ('ask' in answer) setDeleting({ ids, first: answer.ask })
    else await deleted(answer.deleting)
  })

  return (
    <Card>
      <CardContent className="space-y-4 p-5 text-sm">
        <div className="flex flex-wrap items-center gap-3">
          <h2 ref={heading} tabIndex={-1} className="text-lg font-semibold outline-none">{FILTERS[filter]}</h2>
          <label className="flex items-center gap-2 sm:ml-auto">
            Show
            <select value={filter} onChange={e => show(e.target.value as Filter)} className="rounded-md border border-input bg-background px-3 py-1.5">
              {Object.entries(FILTERS).map(([key, name]) => (
                <option key={key} value={key}>{name}{key === 'waiting' && data && ` (${data.waiting})`}</option>
              ))}
            </select>
          </label>
        </div>
        <p className="text-muted-foreground">
          {filter === 'kept' ? 'Pages that an administrator checked. Everybody can open them, and a report does not hide them again. ' : 'Pages that nobody can open any more. '}
          For your protection you see no title, full address or content here. To decide, ask the person who reported the page. Hiding is not
          deleting: <AppLink className="underline" href="/docs/admin/hidden-pages">what the difference is</AppLink>.
        </p>

        {error && <p role="alert" className="text-danger">{error}</p>}
        {error && heldChosen.length > 0 && (
          <Button size="sm" variant="secondary" onClick={() => { setSelected(chosen.filter(id => !heldChosen.includes(id))); setError(null); setDone(n => n + 1) }}>
            Remove them from the selection
          </Button>
        )}
        <p role="status" className="empty:hidden">{message}</p>
        {failure !== null && <LoadFailed what="the hidden pages" error={failure} onRetry={reload} />}
        {!data && failure === null && <p className="text-muted-foreground">Loading…</p>}
        {data && pages.length === 0 && <p className="italic text-muted-foreground">{filter === 'waiting' ? 'Nothing to decide.' : 'No pages here.'}</p>}

        {canSelect && pages.length > 0 && (
          <div className="flex flex-wrap items-center gap-2">
            <Button size="sm" variant="outline" onClick={() => setSelected(pages.map(page => page.id))}>Select all shown</Button>
            {chosen.length > 0 && (
              <>
                <span>{chosen.length} selected</span>
                {filter === 'waiting' && <Button size="sm" variant="outline" onClick={() => keepHidden(chosen)}>Keep hidden<Selected /></Button>}
                <Button size="sm" variant="destructive" onClick={() => askToDelete(chosen)}>Delete for good…<Selected /></Button>
                <Button size="sm" variant="outline" onClick={() => { setSelected([]); setDone(n => n + 1) }}>Clear selection</Button>
              </>
            )}
          </div>
        )}
        <ul className="divide-y">
          {pages.map(page => (
            <Row key={page.id} page={page} selected={canSelect ? chosen.includes(page.id) : null}
              onSelect={on => setSelected(on ? [...chosen, page.id] : chosen.filter(id => id !== page.id))}
              onKeep={filter === 'waiting' ? () => keepHidden([page.id]) : undefined}
              onHide={() => hide([page.id], 'is hidden again', '')}
              onRestore={() => { setError(null); setMessage(''); setRestoring(page) }} onDelete={() => askToDelete([page.id])} />
          ))}
        </ul>
        {(start > 0 || data?.more) && (
          <div className="flex gap-2">
            {start > 0 && <Button size="sm" variant="secondary" onClick={() => { show(filter, start - PER_PAGE); setDone(n => n + 1) }}>Newer</Button>}
            {data?.more && <Button size="sm" variant="secondary" onClick={() => { show(filter, start + PER_PAGE); setDone(n => n + 1) }}>Older</Button>}
          </div>
        )}
      </CardContent>

      {restoring && (
        <ConfirmDialog title={`Show page ${restoring.id} again?`} action="Show again" busyText="Showing…" onConfirm={() => restore(restoring)} onClose={() => setRestoring(null)}>
          <p>Everyone can open it again, with its copies and other versions that were hidden together with it. Later reports will not hide it. You can hide it again here.</p>
        </ConfirmDialog>
      )}
      {deleting && (
        <DeletePages {...deleting} onDone={deleted} onClose={() => setDeleting(null)}
          onRefused={async e => { setDeleting(null); await refused(e) }} />
      )}
    </Card>
  )
}

type RowProps = {
  page: RemovedPage
  /** null: this list has nothing to select for */
  selected: boolean | null
  onSelect: (on: boolean) => void
  onKeep?: () => void
  onHide: () => void
  onRestore: () => void
  onDelete: () => void
}

function Row({ page, selected, onSelect, onKeep, onHide, onRestore, onDelete }: RowProps) {
  const decision = decisionText(page)
  const of = <span className="sr-only">: page {page.id}</span>
  return (
    <li data-page={page.id} className="flex items-start gap-3 py-4">
      {selected !== null && <input type="checkbox" className="mt-1" aria-label={`Select page ${page.id}`} checked={selected} onChange={e => onSelect(e.target.checked)} />}
      <div className="min-w-0 flex-1 space-y-2">
        <p><span className="font-medium">Page {page.id}</span>{page.host && <span className="break-all"> · Site: {page.host}</span>}</p>
        <p className="text-xs text-muted-foreground">{reasonText(page)} · {time(page.hidden_at)}</p>
        {decision && <p className="text-xs text-muted-foreground">{decision}{page.decided_at !== null && ` · ${time(page.decided_at)}`}</p>}
        {page.state === 'deleting' && <p>Waiting to be deleted. This cannot be stopped.</p>}
        {page.state === 'hidden' && page.on_hold && <p>Cannot be deleted while a case on hold uses it: {page.hold_cases.join(', ')}.</p>}
        <div className="flex flex-wrap gap-2 empty:hidden">
          {page.state === 'hidden' && <>
            {onKeep && <Button size="sm" variant="outline" onClick={onKeep}>Keep hidden{of}</Button>}
            <Button size="sm" variant="outline" onClick={onRestore}>Show again{of}</Button>
            {!page.on_hold && <Button size="sm" variant="outline" onClick={onDelete}>Delete for good…{of}</Button>}
          </>}
          {page.state === 'kept' && <Button size="sm" variant="outline" onClick={onHide}>Hide again{of}</Button>}
        </div>
      </div>
    </li>
  )
}

const Selected = () => <span className="sr-only"> (selected pages)</span>
