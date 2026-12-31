import { useState, type ReactNode } from 'react'
import { Button } from './ui/button'

const STEP = 100

/** A page can hold 10,000 links, and showing them all at once freezes the browser. `children` draws the rows it gets */
export default function LongList<T>({ items, children }: { items: T[]; children: (shown: T[]) => ReactNode }) {
  const [limit, setLimit] = useState(STEP)
  return (
    <>
      {children(items.slice(0, limit))}
      {items.length > limit && (
        <div className="flex flex-wrap items-center gap-3 text-sm text-muted-foreground">
          <span role="status">{limit.toLocaleString()} of {items.length.toLocaleString()} shown</span>
          <Button type="button" size="sm" variant="secondary" onClick={() => setLimit(limit + STEP)}>
            Show {Math.min(STEP, items.length - limit)} more
          </Button>
        </div>
      )}
    </>
  )
}
