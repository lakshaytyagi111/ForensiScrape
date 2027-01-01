import { useEffect, useRef, useState } from 'react'
import type { RefObject } from 'react'
import { refreshAlerts } from '../services/alerts'
import api, { ApiError } from '../services/api'
import { links, pages, stateOf, type ChatRequest } from '../services/chatRequests'
import { refusal } from '../services/limits'
import { cleanTitle } from '../services/utils'
import AddressToOpen from './AddressToOpen'
import AppLink from './AppLink'
import SaveToCase from './SaveToCase'
import { Button } from './ui/button'

type Props = {
  request: ChatRequest
  /** It was made a moment ago, so it takes the focus */
  isNew: boolean
  onChange: (now: ChatRequest) => void
  /** The server knows more than this page: load the chat again */
  onReload: () => void
  onNew: (id: number) => void
  /** After Cancel the user goes on typing */
  onCancelled: () => void
}

const time = (seconds: number) => new Date(seconds * 1000).toLocaleString()
const DOUBLE_CLICK_MS = 700

/** One request in the chat. Only its button starts something, and only what the card shows */
export default function ChatRequestCard({ request, isNew, onChange, onReload, onNew, onCancelled }: Props) {
  const { kind, url, host, job, site } = request
  const state = stateOf(request)
  const [error, setError] = useState<{ text: string; lowered: boolean } | null>(null)
  const [busy, setBusy] = useState(false)
  const running = useRef(false)
  const shownAt = useRef(0)
  const card = useRef<HTMLElement>(null)
  const heading = useRef<HTMLHeadingElement>(null)

  useEffect(() => {
    shownAt.current = performance.now()
  }, [])
  useEffect(() => {
    if (isNew) heading.current?.focus()
  }, [isNew])
  useSeen(request, card, onChange)

  const run = async (change: () => Promise<void>) => {
    if (running.current) return
    running.current = true
    setBusy(true)
    setError(null)
    try {
      await change()
    } catch (e) {
      setError({ text: refusal(e), lowered: e instanceof ApiError && e.code === 'limit_lowered' })
      if (e instanceof ApiError && [404, 410].includes(e.status)) onReload()
    }
    running.current = false
    setBusy(false)
  }
  const confirm = () => {
    // The second half of a double click on what made this card
    if (performance.now() - shownAt.current < DOUBLE_CLICK_MS) return
    run(async () => {
      onChange((await api.post(`/api/chats/requests/${request.id}/confirm`)).data)
      heading.current?.focus()
    })
  }
  const cancel = () => run(async () => {
    onChange((await api.post(`/api/chats/requests/${request.id}/cancel`)).data)
    if (state === 'draft' || state === 'removed') onCancelled()
    else heading.current?.focus()
  })
  /** A request never changes after it was shown, so this makes another one, which must be confirmed too */
  const again = () => run(async () => {
    const numbers = kind === 'crawl' ? { max_pages: request.asked_pages ?? request.max_pages, max_depth: request.max_depth } : {}
    onNew((await api.post('/api/chats/requests', { kind, url, chat_id: request.chat_id, ...numbers })).data.request_id)
  })

  // An address from an answer must keep its warning, and only the button of that answer gives it one
  const againButton = (label: string) => !url ? null : request.origin === 'answer'
    ? <p className="text-muted-foreground">To ask again, use the button under the answer.</p>
    : <Button size="sm" variant="secondary" className={WIDE} aria-disabled={busy} onClick={again}>{label}</Button>
  const stopButton = (label: string) => (
    <Button size="sm" variant="secondary" className={WIDE} aria-disabled={busy} onClick={cancel}>{label}</Button>
  )
  const isAdmin = request.crawler_on !== undefined // only administrators get this

  const HEADINGS: Record<typeof state, string> = {
    draft: kind === 'scrape' ? 'Scrape this page?' : isAdmin ? 'Crawl this site?' : 'Ask for a crawl of this site?',
    waiting: 'The crawl waits for an administrator',
    declined: `The crawl was declined${request.decided_by ? ` by ${request.decided_by}` : ''}`,
    cancelled: kind === 'scrape' ? 'Cancelled. Nothing was saved' : 'Withdrawn. Nothing was opened',
    left: 'This card was stopped. The scrape goes on',
    expired: 'This request has expired. Nothing was opened',
    removed: 'This used a page that was removed',
    scraping: 'Scraping…',
    saved: `Saved as page ${job?.session_id}`,
    'page removed': 'The saved page was removed',
    failed: 'Not saved',
    crawl: `The crawl was approved${request.decided_by ? ` by ${request.decided_by}` : ''}`,
  }
  return (
    <section ref={card} data-request={request.id} aria-labelledby={`request-${request.id}`} className="max-w-[95%] space-y-3 rounded-md border bg-card p-4 text-sm">
      <h2 ref={heading} id={`request-${request.id}`} tabIndex={-1} className="font-semibold outline-none">{HEADINGS[state]}</h2>

      {request.origin === 'answer' && state === 'draft' && (
        <p className="rounded-md border-2 border-yellow-500 p-2 font-bold">This address comes from a saved page, not from you. Check it before you start.</p>
      )}
      {url && (
        <div className="space-y-2">
          {kind === 'crawl' && <p>The site <strong className="break-all">{host}</strong>, starting at</p>}
          <AddressToOpen url={url} host={host} />
        </div>
      )}
      {state === 'draft' && <Draft request={request} isAdmin={isAdmin} />}

      {state === 'waiting' && <p>Since {time(request.confirmed_at ?? request.created_at)}. {numbersOf(request)}. It expires {time(request.expires_at)}.</p>}
      {state === 'declined' && <p>{request.note ? <>Note: <span className="break-words">{request.note}</span></> : 'No reason was given.'}</p>}
      {state === 'expired' && request.confirmed_at !== null && <p>No administrator decided within 14 days.</p>}
      {state === 'scraping' && (
        <>
          {request.already_running && <p>You are already scraping this address. This card follows that scrape.</p>}
          <p className="text-muted-foreground">{job?.message || 'Waiting for its turn'}</p>
        </>
      )}
      {state === 'failed' && <p>{job?.message || 'The scrape failed'}</p>}
      {state === 'saved' && job?.final_url && (
        <>
          {job.final_url !== url && <p>The site forwarded to another address: <span className="break-all">{job.final_url}</span></p>}
          {job.fetched_at && (
            <p>{job.reused ? `An earlier copy from ${new Date(job.fetched_at).toLocaleString()} was used. The site was not opened now.` : `Fetched ${new Date(job.fetched_at).toLocaleString()}`}</p>
          )}
        </>
      )}
      {state === 'crawl' && <Crawl request={request} />}

      {error && <p role="alert" className="text-danger">{error.text}</p>}
      <div className="flex flex-wrap items-center gap-2 empty:hidden">
        {state === 'draft' && (
          <>
            <Button size="sm" className={WIDE} aria-disabled={busy} onClick={confirm}>{kind === 'scrape' ? 'Start scrape' : isAdmin ? 'Start crawl' : 'Send request'}</Button>
            {stopButton('Cancel')}
          </>
        )}
        {state === 'draft' && error?.lowered && againButton('Make a new request')}
        {state === 'removed' && request.status === 'draft' && stopButton('Cancel')}
        {(state === 'waiting' || (state === 'removed' && request.status === 'waiting')) && stopButton('Withdraw request')}
        {state === 'scraping' && stopButton(request.already_running ? 'Cancel' : 'Stop')}
        {state === 'scraping' && request.already_running && <span className="text-xs text-muted-foreground">Stops only this card, not the scrape.</span>}
        {state === 'failed' && againButton('Try again')}
        {state === 'expired' && againButton('Ask again')}
        {state === 'saved' && job?.session_id && job.final_url && (
          <>
            <Button size="sm" className={WIDE} asChild>
              <AppLink href={`/scrap-detail/${job.session_id}/${encodeURIComponent(job.final_url)}`}>Open the saved page</AppLink>
            </Button>
            <SaveToCase item={{ session_id: job.session_id }} />
          </>
        )}
      </div>
      {state === 'draft' && <p className="text-xs text-muted-foreground">Nothing has been opened yet. Confirm before {time(request.expires_at)}.</p>}
      {state === 'crawl' && site?.readable && (
        <p className="text-xs text-muted-foreground">
          {isAdmin ? <>You can pause it on the <AppLink className="underline" href="/crawler">Crawler page</AppLink>.</> : 'Only an administrator can pause the crawl.'}
        </p>
      )}
    </section>
  )
}
const WIDE = 'w-full sm:w-auto'

const numbersOf = ({ max_pages, max_depth }: ChatRequest) => `Up to ${pages(max_pages ?? 0)}, ${links(max_depth ?? 0)}`

function Draft({ request, isAdmin }: { request: ChatRequest; isAdmin: boolean }) {
  const onion = request.host?.endsWith('.onion')
  if (request.kind === 'scrape') {
    return (
      <ul className="list-disc space-y-1 pl-5">
        <li>{onion ? 'Onion site' : 'Normal website'}, opened through Tor</li>
        <li>Saves this one page. The site can forward to another address; the result shows the final one</li>
        <li>Other users of this installation can open the saved page</li>
      </ul>
    )
  }
  return (
    <>
      {request.asked_pages !== null && request.max_pages !== null && request.asked_pages > request.max_pages && (
        <p>You asked for {pages(request.asked_pages)}. At most {request.max_pages.toLocaleString()} are allowed here, so the request is for {request.max_pages.toLocaleString()}.</p>
      )}
      <ul className="list-disc space-y-1 pl-5">
        <li>{onion ? 'Onion site' : 'Normal website'}. {numbersOf(request)}, through Tor</li>
        <li>Other users of this installation can open the saved pages</li>
        <li>{isAdmin ? 'The crawler gets this site at once, without another approval' : 'An administrator decides. They see your name, this address and these numbers, not this chat'}</li>
      </ul>
      {request.site_status === 'approved' && <p>This site is approved already. Its settings stay as they are; the numbers above are not used.</p>}
      {request.crawler_on === false && <CrawlerStopped />}
    </>
  )
}

const CrawlerStopped = () => (
  <p>The crawler is stopped. The site waits until you start it on the <AppLink className="underline" href="/crawler">Crawler page</AppLink>.</p>
)

function Crawl({ request }: { request: ChatRequest }) {
  const { site, approved_pages, approved_depth } = request
  const more = (site?.pages_saved ?? 0) > (site?.pages.length ?? 0)
  const unfinished = site?.status === 'approved' && (site.pages_waiting ?? 0) > 0
  const changed = approved_pages !== null && approved_depth !== null && (approved_pages !== request.max_pages || approved_depth !== request.max_depth)
  return (
    <>
      {request.note && <p>Note: <span className="break-words">{request.note}</span></p>}
      {request.kept_settings && <p>The site was approved before, so its settings stay and the numbers of this request are not used.</p>}
      {changed && <p>The limits were changed to {pages(approved_pages)}, {links(approved_depth)}.</p>}
      {!site ? <p>The site is not in the crawler any more.</p> : !site.readable ? (
        <p>You cannot read the crawled pages of this site any more. If you need them, ask an administrator.</p>
      ) : (
        <>
          <p>{pages(site.pages_saved ?? 0)} saved, {(site.pages_waiting ?? 0).toLocaleString()} waiting.{site.status === 'paused' && ' The crawl is paused.'}</p>
          {site.last_error && <p className="break-words">Last problem: {site.last_error}</p>}
          {unfinished && request.crawler_on === false && <CrawlerStopped />}
          {unfinished && request.crawl_waits && <p>The crawler is not running now. The pages come when an administrator starts it.</p>}
          <p>You can ask questions about the pages the crawler saved of this site.</p>
          {site.pages.length > 0 && (
            <details>
              <summary className="cursor-pointer">Newest pages ({site.pages.length}{more && ` of ${site.pages_saved?.toLocaleString()}`})</summary>
              <ul className="mt-2 space-y-1">
                {site.pages.map(page => (
                  <li key={page.id}>
                    <AppLink className="break-all text-xs underline" href={`/scrap-detail/${page.id}/${encodeURIComponent(page.final_url)}`}>
                      Page {page.id}: {cleanTitle(page.title) || page.final_url}
                    </AppLink>
                  </li>
                ))}
              </ul>
              {more && <p className="mt-2">Ask in the chat about the others.</p>}
            </details>
          )}
        </>
      )}
    </>
  )
}

/** Ends the alert about a decision, but only when the card was really on the screen */
function useSeen(request: ChatRequest, card: RefObject<HTMLElement | null>, onChange: (now: ChatRequest) => void) {
  const waiting = !request.decision_seen && (request.status === 'approved' || request.status === 'declined')
  const latest = useRef({ request, onChange })
  useEffect(() => {
    latest.current = { request, onChange }
  })
  useEffect(() => {
    const element = card.current
    if (!waiting || !element) return
    const observer = new IntersectionObserver(async entries => {
      if (document.hidden || !entries.some(entry => entry.isIntersecting)) return
      observer.disconnect()
      try {
        await api.post('/api/chats/requests/seen', { ids: [latest.current.request.id] })
        latest.current.onChange({ ...latest.current.request, decision_seen: true })
        refreshAlerts()
      } catch {
        // then the alert stays, which is no harm
      }
    })
    const look = () => {
      observer.unobserve(element) // observing again reports the present state
      observer.observe(element)
    }
    look()
    document.addEventListener('visibilitychange', look)
    return () => {
      observer.disconnect()
      document.removeEventListener('visibilitychange', look)
    }
  }, [waiting, card])
}
