import { useEffect, useId, useRef, useState, type FormEvent } from 'react'
import { Search, X } from 'lucide-react'
import { useAddressQuery } from '../hooks/useAddressQuery'
import { go } from '../services/navigate'
import { Input } from './ui/input'

const LABEL = 'Search your saved pages'

/** In the header. In a narrow window it is a button that opens the field over the header */
export default function SearchField({ path }: { path: string }) {
  const query = useAddressQuery()
  const shown = (path === '/pages' && query.get('q')) || ''
  const [open, setOpen] = useState(false)
  const button = useRef<HTMLButtonElement>(null)
  const close = () => {
    setOpen(false)
    button.current?.focus()
  }
  return (
    <>
      <div className="hidden md:block"><Form key={shown} start={shown} /></div>
      <button ref={button} className="rounded-md p-2 hover:bg-neutral-100 md:hidden dark:hover:bg-neutral-800" aria-label={LABEL} aria-expanded={open} onClick={() => setOpen(true)}>
        <Search className="h-4 w-4 text-neutral-600 dark:text-neutral-400" />
      </button>
      {open && (
        <div className="absolute inset-0 z-10 flex items-center gap-2 bg-background px-4 md:hidden" onKeyDown={e => { if (e.key === 'Escape') close() }}>
          <div className="min-w-0 flex-1"><Form start={shown} focus onDone={() => setOpen(false)} /></div>
          <button className="rounded-md p-2 hover:bg-neutral-100 dark:hover:bg-neutral-800" aria-label="Close the search" onClick={close}><X className="h-4 w-4" /></button>
        </div>
      )}
    </>
  )
}

function Form({ start, focus = false, onDone }: { start: string; focus?: boolean; onDone?: () => void }) {
  const [text, setText] = useState(start)
  const field = useRef<HTMLInputElement>(null)
  const id = useId()
  useEffect(() => {
    if (focus) field.current?.focus()
  }, [focus])
  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (!text.trim()) return
    onDone?.()
    go(`/pages?q=${encodeURIComponent(text.trim())}`)
  }
  return (
    <form role="search" onSubmit={submit}>
      <label htmlFor={id} className="sr-only">{LABEL}</label>
      <Input ref={field} id={id} type="search" maxLength={200} autoComplete="off" spellCheck={false} className="h-8 w-full md:w-72" placeholder="Page, site, wallet, contact" value={text} onChange={e => setText(e.target.value)} />
    </form>
  )
}
