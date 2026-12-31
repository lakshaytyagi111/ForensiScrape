import { useId, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { ApiError } from '../services/api'
import { deletePages, pagesText } from '../services/removedPages'
import type { Deletion } from '../services/removedPages'
import { Dialog } from './ConfirmDialog'
import { Button } from './ui/button'
import { Input } from './ui/input'

type Props = {
  ids: number[]
  /** What the server said when it was asked for the number of pages */
  first: Deletion
  /** The pages are being deleted: how many, 0 if that was ordered before */
  onDone: (pages: number) => void
  /** Nothing was deleted, and the list is not up to date */
  onRefused: (error: ApiError) => void
  onClose: () => void
}

/** The number is always typed by a person. Never fill it in or send it again without them */
export default function DeletePages({ ids, first, onDone, onRefused, onClose }: Props) {
  const [ask, setAsk] = useState(first)
  const [typed, setTyped] = useState('')
  const [wrong, setWrong] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const running = useRef(false)
  const field = useRef<HTMLInputElement>(null)
  const id = useId()
  const { pages, held } = ask
  const more = pages - ids.length

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (running.current) return
    setError(null)
    if (typed.trim() !== String(pages)) {
      setWrong(true)
      field.current?.focus()
      return
    }
    running.current = true
    setBusy(true)
    try {
      const answer = await deletePages(ids, pages)
      if ('deleting' in answer) return onDone(answer.deleting)
      setAsk(answer.ask)
      setTyped('')
      setError(`Nothing was deleted. The number has changed meanwhile, from ${pages} to ${answer.ask.pages}. Check it, and type the new number if you still want this.`)
      field.current?.focus()
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) return onRefused(err)
      setError((err as Error).message)
    } finally {
      running.current = false
      setBusy(false)
    }
  }

  return (
    <Dialog title={pages === 1 && ids.length === 1 ? `Delete page ${ids[0]} for good?` : `Delete ${pagesText(pages)} for good?`} onClose={onClose}>
      <p id={`${id}w`} className="rounded-md border-2 border-red-700 p-3 font-bold dark:border-red-400">
        This cannot be undone. Backups and database logs still hold the page. In some countries you must report or preserve such
        material first.
      </p>
      {more > 0 && (
        <p>You chose {pagesText(ids.length)}. {more} more {more === 1 ? 'is a copy or another saved version and goes' : 'are copies or other saved versions and go'} too.</p>
      )}
      {held.length > 0 && <p>Not deleted, because a case on hold uses them: {held.join(', ')}. They stay hidden.</p>}
      <p>
        Deleted are the saved pages, everything found in them, and the answers and case entries that used them. The page numbers, hashes that
        keep the pages from coming back, the date and your name stay. So does what people typed themselves, such as questions and notes.
      </p>
      <p>If you are not sure, keep them hidden. Nobody can open them then.</p>
      <form onSubmit={submit} noValidate className="space-y-4">
        <div className="space-y-1">
          <label htmlFor={id} className="font-medium">Type {pages} to confirm</label>
          <Input ref={field} id={id} inputMode="numeric" autoComplete="off" maxLength={10} aria-invalid={wrong || undefined}
            aria-describedby={`${id}w ${id}h`} value={typed} onChange={e => { setTyped(e.target.value); setWrong(false) }} />
          <p id={`${id}h`} className="text-xs text-muted-foreground">
            {pages === 1 ? 'The number of pages. One page, so type 1' : 'The number of pages'}
          </p>
          {wrong && <p role="alert" className="text-danger">That is not the number of pages. Type {pages}.</p>}
        </div>
        {error && <p role="alert" className="text-danger">{error}</p>}
        <div className="flex flex-wrap gap-2">
          <Button type="submit" variant="destructive" aria-disabled={busy} aria-describedby={`${id}w`}>{busy ? 'Deleting…' : 'Delete for good'}</Button>
          <Button type="button" variant="secondary" onClick={onClose}>Keep hidden</Button>
        </div>
      </form>
    </Dialog>
  )
}
