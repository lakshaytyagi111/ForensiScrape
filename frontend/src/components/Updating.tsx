import { useEffect, useLayoutEffect, useRef } from 'react'
import { RefreshCw, TriangleAlert } from 'lucide-react'

/** Covers the page while the server updates its database. Requests wait and go on by themselves, see services/api.ts */
export default function Updating({ message, failed, overPage }: { message: string; failed: boolean; overPage?: boolean }) {
  const box = useRef<HTMLDivElement>(null)
  const before = useRef<Element | null>(null)

  // Two effects: the page below is inert, so its focus must be read before that takes effect and given back after it ended
  useLayoutEffect(() => {
    before.current = document.activeElement
  }, [])
  useEffect(() => {
    box.current?.focus()
    return () => {
      if (before.current instanceof HTMLElement) before.current.focus({ preventScroll: true })
    }
  }, [])

  return (
    <div ref={box} tabIndex={-1} role="status" className="fixed inset-0 z-50 flex flex-col items-center justify-center bg-background px-6 text-center text-foreground outline-none">
      {failed ? (
        <>
          <TriangleAlert className="h-10 w-10 text-danger" />
          <h1 className="mt-6 text-2xl font-semibold">The update did not finish</h1>
          <p className="mt-3 max-w-md text-sm">The database could not be changed to the new version. Do not delete anything.</p>
          <p className="mt-3 max-w-md text-sm [overflow-wrap:anywhere]">
            If you started the app on this computer, look at the last lines of <code>backend\.local\logs\backend.err.log</code>. Otherwise tell the operator.
          </p>
        </>
      ) : (
        <>
          <RefreshCw className="h-10 w-10 text-muted-foreground motion-safe:animate-spin motion-safe:[animation-duration:3s]" />
          <h1 className="mt-6 text-2xl font-semibold">ForensiScrape is being updated</h1>
          <p className="mt-3 max-w-md text-sm text-muted-foreground">{message}</p>
          {overPage && <p className="mt-3 max-w-md text-sm text-muted-foreground">You stay logged in, and what you typed is still there afterwards.</p>}
        </>
      )}
    </div>
  )
}
