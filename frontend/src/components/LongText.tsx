import { useState } from 'react'
import { Button } from './ui/button'

const FIRST = 100_000

/** The source of a page, which can be 10 MB. Always plain text */
export default function LongText({ text }: { text: string }) {
  const [all, setAll] = useState(false)
  const cut = !all && text.length > FIRST
  return (
    <>
      <div className="bg-muted/50 p-3 mt-2 rounded-md max-h-[500px] overflow-y-auto">
        <pre className="text-xs whitespace-pre-wrap break-all">{cut ? text.slice(0, FIRST) : text}</pre>
      </div>
      {cut && (
        <div className="mt-2 flex flex-wrap items-center gap-3 text-sm text-muted-foreground">
          <span>First {FIRST.toLocaleString()} of {text.length.toLocaleString()} characters</span>
          <Button type="button" size="sm" variant="secondary" onClick={() => setAll(true)}>Show all</Button>
        </div>
      )}
    </>
  )
}
