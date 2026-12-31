import { useEffect, useLayoutEffect, useRef } from 'react'
import { RefreshCw } from 'lucide-react'

/** Covers the page while the server updates its database. Requests wait and go on by themselves, see services/api.ts */
export default function Updating({ message }: { message: string }) {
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
      <RefreshCw className="h-10 w-10 text-muted-foreground motion-safe:animate-spin motion-safe:[animation-duration:3s]" />
      <h1 className="mt-6 text-2xl font-semibold">ForensiScrape is being updated</h1>
      <p className="mt-3 max-w-md text-sm text-muted-foreground">{message}</p>
      <p className="mt-3 max-w-md text-sm text-muted-foreground">You stay logged in, and what you typed is still there afterwards.</p>
    </div>
  )
}
