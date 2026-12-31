import { useEffect, useId, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { Button } from './ui/button'

/**
 * A question on top of the page, open as long as it is rendered. The focus starts on the heading, never on a button, and
 * returns to where it was. Escape calls onClose.
 */
export function Dialog({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const dialog = useRef<HTMLDialogElement>(null)
  const heading = useRef<HTMLHeadingElement>(null)
  const opener = useRef<Element | null>(null)
  const id = useId()

  useEffect(() => {
    opener.current ??= document.activeElement
    if (!dialog.current?.open) dialog.current?.showModal()
    heading.current?.focus()
    return () => {
      // The list below may have been loaded again, without the button
      const before = opener.current
      const target = before instanceof HTMLElement && before.isConnected ? before : document.getElementById('main')
      target?.focus({ preventScroll: true })
    }
  }, [])

  return (
    <dialog ref={dialog} aria-labelledby={id} onClose={onClose}
      className="m-auto max-h-[calc(100dvh-1.5rem)] w-[32rem] max-w-[calc(100vw-1.5rem)] overflow-y-auto rounded-lg border bg-background p-5 text-sm text-foreground [overflow-wrap:anywhere] backdrop:bg-black/50">
      <div className="space-y-4">
        <h2 ref={heading} id={id} tabIndex={-1} className="text-lg font-semibold outline-none">{title}</h2>
        {children}
      </div>
    </dialog>
  )
}

type Props = {
  title: string
  children: ReactNode
  /** The button, and what it says meanwhile */
  action: string
  busyText: string
  destructive?: boolean
  /** Closes the dialog itself, by not rendering it any more. If it throws, the dialog stays and shows the error */
  onConfirm: () => Promise<void>
  onClose: () => void
}

export default function ConfirmDialog({ title, children, action, busyText, destructive, onConfirm, onClose }: Props) {
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const running = useRef(false) // a double click comes before the next render

  const confirm = async () => {
    if (running.current) return
    running.current = true
    setBusy(true)
    setError(null)
    try {
      await onConfirm()
    } catch (e) {
      setError((e as Error).message)
    }
    setBusy(false)
    running.current = false
  }
  return (
    <Dialog title={title} onClose={onClose}>
      {children}
      {error && <p role="alert" className="text-danger">{error}</p>}
      <div className="flex flex-wrap gap-2">
        <Button variant={destructive ? 'destructive' : 'default'} aria-disabled={busy} onClick={confirm}>{busy ? busyText : action}</Button>
        <Button variant="secondary" onClick={onClose}>Cancel</Button>
      </div>
    </Dialog>
  )
}
