import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import AddressWarning from '../components/AddressWarning'
import AppLink from '../components/AppLink'
import CopyButton from '../components/CopyButton'
import FirstSteps from '../components/FirstSteps'
import LimitUsage from '../components/LimitUsage'
import LoadFailed from '../components/LoadFailed'
import SaveToCase from '../components/SaveToCase'
import TextField from '../components/TextField'
import { Button } from '../components/ui/button'
import { useLoad } from '../hooks/useLoad'
import { useNewQuery } from '../hooks/useNewQuery'
import { useScrapeJob } from '../hooks/useScrapeJob'
import { getAbout } from '../services/about'
import api from '../services/api'
import { SCRAPE_LIMITS } from '../services/limits'
import { timeText } from '../services/time'
import type { ScrapSession } from '../services/types'
import { cleanTitle, hostOf } from '../services/utils'

/** Save a page, and find it again */
export default function Pages({ isAdmin }: { isAdmin: boolean }) {
  const job = useScrapeJob()
  const [total, setTotal] = useState<number | null>(null)
  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold">Saved pages</h1>
      {total !== null && <FirstSteps isAdmin={isAdmin} hasPages={total > 0} />}
      <SavePage job={job} />
      <List newest={job.result?.session_id ?? null} onTotal={setTotal} />
    </div>
  )
}

/** ?url=ADDRESS fills in the address, &again=1 ticks the box. Nothing starts before the button is pressed */
function SavePage({ job }: { job: ReturnType<typeof useScrapeJob> }) {
  const [url, setUrl] = useState(() => new URLSearchParams(window.location.search).get('url') ?? '')
  const [again, setAgain] = useState(() => new URLSearchParams(window.location.search).get('again') === '1')
  const [missing, setMissing] = useState(false)
  const form = useRef<HTMLFormElement>(null)
  const button = useRef<HTMLButtonElement>(null)
  const focusField = () => setTimeout(() => form.current?.querySelector<HTMLInputElement>('[name=url]')?.focus(), 0) // after the heading got it
  useNewQuery('url', wanted => {
    setUrl(wanted)
    setAgain(new URLSearchParams(window.location.search).get('again') === '1')
    focusField()
  })
  useEffect(() => {
    if (!new URLSearchParams(window.location.search).get('url')) return
    const timer = focusField()
    return () => clearTimeout(timer)
  }, [])

  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (job.busy) return
    setMissing(!url.trim())
    if (url.trim()) job.start(url, again)
  }
  return (
    <section aria-label="Save a page" className="space-y-3">
      <form ref={form} onSubmit={submit} noValidate className="space-y-3 rounded-lg border bg-card p-4">
        <TextField label="Address of the page" name="url" autoComplete="off" autoCapitalize="none" spellCheck={false} maxLength={2048} value={url} onChange={setUrl}
          hint="For example http://….onion/ or https://example.org. It is opened through Tor." error={missing ? 'Enter an address' : undefined} />
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={again} onChange={e => setAgain(e.target.checked)} />
          Fetch it again, even if a recent copy exists
        </label>
        <div className="flex flex-wrap gap-2">
          <Button ref={button} type="submit" aria-disabled={job.busy}>{job.busy ? 'Saving…' : 'Save page'}</Button>
          {job.canCancel && <Button type="button" variant="outline" onClick={async () => { if (await job.cancel()) button.current?.focus() }}>Cancel</Button>}
        </div>
        <LimitUsage names={SCRAPE_LIMITS} version={`${job.starting} ${job.busy}`} />
        <p className="text-xs text-muted-foreground">Saved pages are shared: other users of this installation can open them. Your chats and cases are not.</p>
      </form>

      {job.error && <p role="alert" className="rounded-md border border-red-200 bg-red-50 p-4 text-sm text-red-700">{job.error}</p>}
      {/* Always there, or a screen reader would not say the end. The box below shows it to the others */}
      <div role="status" className={job.busy ? 'flex items-center gap-3 text-sm text-muted-foreground' : job.cancelled ? 'text-sm' : 'sr-only'}>
        {job.busy && (
          <>
            <div className="h-4 w-4 rounded-full border-2 border-current border-t-transparent motion-safe:animate-spin" />
            {job.offline ? 'The app is not running, or this browser cannot reach it. Your page is not lost. Asking again…' : job.message || 'Waiting for the server…'}
          </>
        )}
        {!job.busy && job.cancelled && 'Cancelled. Nothing was saved.'}
        {!job.busy && job.result && `Finished. Saved as page ${job.result.session_id}.`}
      </div>

      {job.result && (
        <div className="space-y-3 rounded-lg border bg-card p-4 text-sm">
          <h2 className="text-lg font-semibold">Saved as page {job.result.session_id}</h2>
          <p className="break-all">{job.result.final_url}</p>
          <p className="text-muted-foreground">
            {job.reused
              ? `This is an earlier copy from ${timeText(job.result.fetched_at)}. The site was not opened now. To fetch it again, tick the box above and press Save page.`
              : `Fetched ${timeText(job.result.fetched_at)}`}
          </p>
          <div className="flex flex-wrap items-center gap-3">
            <Button size="sm" asChild>
              <AppLink href={`/pages/${job.result.session_id}/${encodeURIComponent(job.result.final_url)}`}>Open page {job.result.session_id}</AppLink>
            </Button>
            <SaveToCase key={job.result.session_id} item={{ session_id: job.result.session_id }} />
          </div>
        </div>
      )}
    </section>
  )
}

const PART = 50

/** newest: a page that was just saved, so the list is old now */
function List({ newest, onTotal }: { newest: number | null; onTotal: (total: number) => void }) {
  const [earlier, setEarlier] = useState(false)
  const query = `/api/scrap/my-scraps?limit=${PART}${earlier ? '' : '&latest=1'}`
  const [data, setData] = useState<{ rows: ScrapSession[]; next: number | null; total: number; query: string } | null>(null)
  const [failure, setFailure] = useState<{ error: unknown; more: boolean } | null>(null)
  const request = useRef(0)
  const { data: about } = useLoad(getAbout)

  const load = useCallback(async () => {
    const mine = ++request.current
    try {
      const { data: rows, next_before, total } = await api.get(query)
      if (mine !== request.current) return // a later request knows more
      setData({ rows, next: next_before, total, query })
      setFailure(null)
      onTotal(total)
    } catch (error) {
      if (mine === request.current) setFailure({ error, more: false })
    }
  }, [query, onTotal])
  useEffect(() => {
    const timer = setTimeout(load, 0)
    return () => clearTimeout(timer)
  }, [load, newest])

  const more = async () => {
    if (!data?.next) return
    const mine = ++request.current
    try {
      const answer = await api.get(`${query}&before=${data.next}`)
      if (mine !== request.current) return
      setData({ ...data, rows: [...data.rows, ...answer.data], next: answer.next_before })
      setFailure(null)
    } catch (error) {
      if (mine === request.current) setFailure({ error, more: true })
    }
  }
  const shown = data?.query === query ? data : null
  return (
    <section aria-labelledby="saved-pages" className="space-y-3">
      <div className="flex flex-wrap items-center gap-x-6 gap-y-2">
        <h2 id="saved-pages" className="text-lg font-semibold">{shown ? (shown.total === 1 ? '1 page' : `${shown.total.toLocaleString()} pages`) : 'Your pages'}</h2>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={earlier} onChange={e => setEarlier(e.target.checked)} />
          Show earlier versions
        </label>
      </div>
      {about?.keep_pages_days && <p className="text-sm text-muted-foreground">Pages older than {about.keep_pages_days} days are deleted, except pages in a case.</p>}
      {!shown && !failure && <p className="text-sm text-muted-foreground">Loading your saved pages…</p>}
      {failure && !failure.more && <LoadFailed what="your saved pages" error={failure.error} onRetry={load} />}
      {shown?.total === 0 && <p className="text-sm italic text-muted-foreground">No saved pages yet. Enter an address above to save the first one.</p>}
      {shown && shown.rows.length > 0 && (
        <>
          <AddressWarning />
          <ul className="divide-y rounded-lg border bg-card">
            {shown.rows.map(row => <Row key={row.id} row={row} />)}
          </ul>
        </>
      )}
      {failure?.more && <LoadFailed what="more pages" error={failure.error} onRetry={more} />}
      {shown?.next && !failure?.more && <Button variant="secondary" onClick={more}>Show {Math.min(PART, shown.total - shown.rows.length)} more</Button>}
    </section>
  )
}

const count = (n: number | undefined, one: string, many: string) => (n ? `${n.toLocaleString()} ${n === 1 ? one : many}` : null)

function Row({ row }: { row: ScrapSession }) {
  const { title, final_url: url, total_crypto_addresses, total_regular_emails } = row.content_summary
  const facts = [
    `Saved ${timeText(row.created_at)}`,
    row.earlier ? `${row.earlier.toLocaleString()} earlier` : null,
    count(total_crypto_addresses, 'wallet', 'wallets'),
    count(total_regular_emails, 'e-mail address', 'e-mail addresses'),
  ]
  const name = cleanTitle(title) || 'Page without a title'
  return (
    <li className="flex flex-wrap items-center gap-x-4 gap-y-2 p-4">
      <div className="min-w-0 basis-full text-sm sm:flex-1 sm:basis-0">
        {url
          ? <AppLink className="line-clamp-2 font-medium [overflow-wrap:anywhere] hover:underline" href={`/pages/${row.id}/${encodeURIComponent(url)}`}>{name}</AppLink>
          : <span className="line-clamp-2 font-medium [overflow-wrap:anywhere]">{name}</span>}
        <p className="break-all text-muted-foreground">{hostOf(url)}</p>
        <p className="text-xs text-muted-foreground">{facts.filter(Boolean).join(' · ')}</p>
      </div>
      <SaveToCase item={{ session_id: row.id }} />
      {url && <CopyButton value={url} label="Copy address" />}
    </li>
  )
}
