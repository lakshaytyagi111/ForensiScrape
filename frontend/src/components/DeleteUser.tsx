import { useId, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { ApiError } from '../services/api'
import { deleteUser, type UserDeletion } from '../services/deleteUser'
import { Dialog } from './ConfirmDialog'
import { Button } from './ui/button'
import { Input } from './ui/input'

type Props = {
  id: number
  /** What the server said when it was asked what would be deleted */
  first: UserDeletion
  onDone: () => void
  /** Nothing was deleted, and the list is not up to date */
  onRefused: (error: ApiError) => void
  onClose: () => void
}

const count = (n: number, one: string, many: string) => `${n.toLocaleString()} ${n === 1 ? one : many}`

/** The name is always typed by a person. Never fill it in or send it again without them */
export default function DeleteUser({ id, first, onDone, onRefused, onClose }: Props) {
  const [ask, setAsk] = useState(first)
  const [typed, setTyped] = useState('')
  const [wrong, setWrong] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const running = useRef(false)
  const field = useRef<HTMLInputElement>(null)
  const key = useId()
  const { username, cases, chats, pages } = ask

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (running.current) return
    setError(null)
    if (typed.trim() !== username) {
      setWrong(true)
      field.current?.focus()
      return
    }
    running.current = true
    setBusy(true)
    try {
      const again = await deleteUser(id, typed.trim())
      if (!again) return onDone()
      setAsk(again)
      setTyped('')
      setError('Nothing was deleted. The name has changed meanwhile. Check it, and type the new name if you still want this.')
      field.current?.focus()
    } catch (err) {
      if (err instanceof ApiError && [404, 409].includes(err.status)) return onRefused(err)
      setError((err as Error).message)
    } finally {
      running.current = false
      setBusy(false)
    }
  }
  return (
    <Dialog title={`Delete ${username} for good?`} onClose={onClose}>
      <p id={`${key}w`} className="rounded-md border-2 border-red-700 p-3 font-bold dark:border-red-400">
        This cannot be undone or stopped. {username} is logged out at once, and {count(cases, 'case', 'cases')} and {count(chats, 'chat', 'chats')} are deleted.
      </p>
      {cases > 0 && <p>If somebody still needs the cases, ask {username} for the reports first.</p>}
      <p>Also deleted are their watches, open requests, waiting scrapes, own limits and setup links.</p>
      <p>
        {pages === 0 ? 'They have no saved pages.' : `${count(pages, 'saved page stays', 'saved pages stay')}, without the name.`} Backups, the
        admin log and the request log can still name this user.
      </p>
      <p>To only stop them from logging in, use <strong>Deactivate</strong> instead. Then nothing is lost.</p>
      <form onSubmit={submit} noValidate className="space-y-4">
        <div className="space-y-1">
          <label htmlFor={key} className="font-medium">Type {username} to confirm</label>
          <Input ref={field} id={key} autoComplete="off" autoCapitalize="none" spellCheck={false} maxLength={50} aria-invalid={wrong || undefined}
            aria-describedby={`${key}w`} value={typed} onChange={e => { setTyped(e.target.value); setWrong(false) }} />
          {wrong && <p role="alert" className="text-danger">That is not the username. Capital letters count too.</p>}
        </div>
        {error && <p role="alert" className="text-danger">{error}</p>}
        <div className="flex flex-wrap gap-2">
          <Button type="submit" variant="destructive" aria-disabled={busy} aria-describedby={`${key}w`}>{busy ? 'Deleting…' : 'Delete for good'}</Button>
          <Button type="button" variant="secondary" onClick={onClose}>Cancel</Button>
        </div>
      </form>
    </Dialog>
  )
}
