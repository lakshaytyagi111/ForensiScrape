import { useId, useState, type ReactNode } from 'react'
import { Button } from './ui/button'
import { Input } from './ui/input'

const STEP = 100
const FILTER_FROM = 20

type Props<T> = {
  items: T[]
  /** Draws the rows it gets */
  children: (shown: T[]) => ReactNode
  /** What an entry says. Long lists then get a field that searches all entries; the browser's own search finds only those that are shown */
  textOf?: (item: T) => string
}

/** A page can hold 10,000 links, and showing them all at once freezes the browser */
export default function LongList<T>({ items, children, textOf }: Props<T>) {
  const [limit, setLimit] = useState(STEP)
  const [filter, setFilter] = useState('')
  const id = useId()
  const wanted = filter.trim().toLowerCase()
  const found = wanted && textOf ? items.filter(item => textOf(item).toLowerCase().includes(wanted)) : items
  return (
    <>
      {textOf && items.length > FILTER_FROM && (
        <div className="flex flex-wrap items-center gap-3 text-sm">
          <label htmlFor={id}>Filter</label>
          <Input id={id} className="h-8 w-60" value={filter} onChange={e => { setFilter(e.target.value); setLimit(STEP) }} />
          <span role="status" className="text-muted-foreground">{wanted && `${found.length.toLocaleString()} of ${items.length.toLocaleString()}`}</span>
        </div>
      )}
      {children(found.slice(0, limit))}
      {found.length > limit && (
        <div className="flex flex-wrap items-center gap-3 text-sm text-muted-foreground">
          <span role="status">{limit.toLocaleString()} of {found.length.toLocaleString()} shown</span>
          <Button type="button" size="sm" variant="secondary" onClick={() => setLimit(limit + STEP)}>
            Show {Math.min(STEP, found.length - limit)} more
          </Button>
        </div>
      )}
    </>
  )
}
