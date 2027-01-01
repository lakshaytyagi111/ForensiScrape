import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import api from '../services/api'
import type { Offer } from '../services/chatRequests'
import { refusal } from '../services/limits'
import TextField from './TextField'
import { Button } from './ui/button'

type Props = {
  offer: Offer
  /** null makes a new chat */
  chatId: number | null
  onCreated: (chat: number, request: number) => void
  onCancel: () => void
}

/** The same as @scrape and @crawl, for those who do not know them. It only makes the card, which must be confirmed */
export default function RequestForm({ offer, chatId, onCreated, onCancel }: Props) {
  const [kind, setKind] = useState<'scrape' | 'crawl'>(offer.scrape ? 'scrape' : 'crawl')
  const [url, setUrl] = useState('')
  const [most, setMost] = useState(String(Math.min(50, offer.max_pages)))
  const [depth, setDepth] = useState(String(Math.min(2, offer.max_depth)))
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const running = useRef(false)
  const heading = useRef<HTMLHeadingElement>(null)
  useEffect(() => heading.current?.focus(), [])

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (running.current) return
    running.current = true
    setBusy(true)
    setError(null)
    try {
      const numbers = kind === 'crawl' ? { max_pages: Number(most), max_depth: Number(depth) } : {}
      const { id, request_id } = (await api.post('/api/chats/requests', { kind, url, chat_id: chatId, ...numbers })).data
      onCreated(id, request_id)
    } catch (err) {
      setError(refusal(err))
    }
    running.current = false
    setBusy(false)
  }
  const KINDS = [
    ['scrape', offer.scrape, 'Scrape: save one page'],
    ['crawl', offer.crawl, `Crawl: visit the pages of a site${offer.needs_approval ? '. An administrator decides' : ''}`],
  ] as const
  return (
    <form onSubmit={submit} className="mb-2 max-h-[60vh] space-y-3 overflow-y-auto rounded-md border bg-card p-4 text-sm">
      <h2 ref={heading} tabIndex={-1} className="font-semibold outline-none">Scrape or crawl</h2>
      <fieldset className="space-y-1">
        <legend className="mb-1 font-medium">What do you want?</legend>
        {KINDS.map(([key, offered, label]) => offered && (
          <label key={key} className="flex items-start gap-2">
            <input type="radio" name="kind" className="mt-1" checked={kind === key} onChange={() => setKind(key)} />
            {label}
          </label>
        ))}
      </fieldset>
      <TextField label="Address" required maxLength={2048} autoComplete="off" spellCheck={false} hint="For example http://….onion/ or https://example.org" value={url} onChange={setUrl} />
      {kind === 'crawl' && (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <TextField label="Most pages" type="number" required min={1} max={offer.max_pages} hint={`At most ${offer.max_pages.toLocaleString()}`} value={most} onChange={setMost} />
          <TextField label="How many links deep" type="number" required min={0} max={offer.max_depth} hint={`0 is only the first page. At most ${offer.max_depth}`} value={depth} onChange={setDepth} />
        </div>
      )}
      {error && <p role="alert" className="text-danger">{error}</p>}
      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" type="submit" aria-disabled={busy}>{busy ? 'Checking…' : 'Continue'}</Button>
        <Button size="sm" type="button" variant="secondary" onClick={onCancel}>Cancel</Button>
        <span className="text-xs text-muted-foreground">Nothing is opened yet. You see the address again and confirm it.</span>
      </div>
    </form>
  )
}
