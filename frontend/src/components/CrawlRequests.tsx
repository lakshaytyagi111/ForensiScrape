import { useEffect, useRef, useState } from 'react'
import { useLoad } from '../hooks/useLoad'
import ErrorPage from '../pages/ErrorPage'
import { refreshAlerts } from '../services/alerts'
import api, { ApiError } from '../services/api'
import { links, pages } from '../services/chatRequests'
import AddressToOpen from './AddressToOpen'
import AppLink from './AppLink'
import LoadFailed from './LoadFailed'
import TextField from './TextField'
import { Button } from './ui/button'
import { Card, CardContent } from './ui/card'

type Waiting = {
  id: number
  user: string
  url: string
  host: string
  max_pages: number
  max_depth: number
  confirmed_at: number
  expires_at: number
  /** null: the site is not in the directory */
  site_status: string | null
}

const getWaiting = async (): Promise<{ requests: Waiting[]; count: number; crawler_on: boolean }> => (await api.get('/api/admin/crawl-requests')).data
const time = (seconds: number) => new Date(seconds * 1000).toLocaleString()

/** Crawls that users asked for in a chat. The chat itself is never shown here */
export default function CrawlRequests() {
  const { data, error: failure, reload } = useLoad(getWaiting, 15000)
  const [message, setMessage] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [done, setDone] = useState(0)
  const heading = useRef<HTMLHeadingElement>(null)
  useEffect(() => {
    if (done) heading.current?.focus()
  }, [done])

  if (failure instanceof ApiError && [401, 403].includes(failure.status)) return <ErrorPage error={failure} />

  const finish = async (text: string, failed: boolean) => {
    setMessage(failed ? '' : text)
    setError(failed ? text : null)
    refreshAlerts()
    await reload()
    setDone(n => n + 1)
  }
  return (
    <Card>
      <CardContent className="space-y-4 p-5 text-sm">
        <h2 ref={heading} tabIndex={-1} className="text-lg font-semibold outline-none">Crawl requests{data && ` (${data.count})`}</h2>
        <p className="text-muted-foreground">
          Users asked for these in the chat. You see their name, the address and the numbers, not the chat. Who may ask, and for how many pages, is
          in the <AppLink className="underline" href="/admin/settings">settings</AppLink>.
        </p>
        {error && <p role="alert" className="text-danger">{error}</p>}
        <p role="status" className="empty:hidden">{message}</p>
        {failure !== null && <LoadFailed what="the crawl requests" error={failure} onRetry={reload} />}
        {!data && failure === null && <p className="text-muted-foreground">Loading…</p>}
        {data?.crawler_on === false && (
          <p className="rounded-md border border-yellow-500 p-3">
            The crawler is stopped. Sites you approve wait until you start it. <AppLink className="underline" href="/admin/crawler">Open the crawler</AppLink>
          </p>
        )}
        {data?.requests.length === 0 && <p className="italic text-muted-foreground">No requests.</p>}
        <ul className="divide-y">
          {data?.requests.map(request => <Row key={request.id} request={request} crawlerOn={data.crawler_on} onDone={finish} />)}
        </ul>
        {data && data.count > data.requests.length && <p className="text-xs text-muted-foreground">Only the oldest {data.requests.length} are shown.</p>}
      </CardContent>
    </Card>
  )
}

function Row({ request, crawlerOn, onDone }: { request: Waiting; crawlerOn: boolean; onDone: (text: string, failed: boolean) => Promise<void> }) {
  const { id, user, host } = request
  const [most, setMost] = useState(String(request.max_pages))
  const [depth, setDepth] = useState(String(request.max_depth))
  const [note, setNote] = useState('')
  const [problem, setProblem] = useState<{ text: string; lowered: boolean } | null>(null)
  const [busy, setBusy] = useState(false)
  const running = useRef(false)
  const form = useRef<HTMLFormElement>(null)
  const approved = request.site_status === 'approved'
  const closed = request.site_status === 'paused' || request.site_status === 'blocked'

  const decide = async (approve: boolean) => {
    if (running.current || (approve && !form.current?.reportValidity())) return
    running.current = true
    setBusy(true)
    setProblem(null)
    try {
      // Only numbers that were typed: the server asks for one if the request is above what is allowed now
      const numbers = approve && !approved ? {
        ...((problem?.lowered || Number(most) !== request.max_pages) && { max_pages: Number(most) }),
        ...(Number(depth) !== request.max_depth && { max_depth: Number(depth) }),
      } : {}
      await api.post(`/api/admin/crawl-requests/${id}/decision`, { approve, ...(note.trim() && { note }), ...numbers })
      await onDone(approve ? `Approved. ${crawlerOn ? `The crawler takes ${host}` : `${host} waits until the crawler is started`}.` : `Declined. ${user} sees this in the chat.`, false)
    } catch (e) {
      const { status, code, message } = e as ApiError
      if (code === 'limit_lowered') {
        setMost('')
        setProblem({ text: message, lowered: true })
        form.current?.querySelector<HTMLInputElement>('[name=max_pages]')?.focus()
      } else if ([404, 410].includes(status) || (status === 409 && code !== 'site_closed')) {
        await onDone(`${host}: ${message}`, true) // it does not wait any more
      } else setProblem({ text: message, lowered: false })
    }
    running.current = false
    setBusy(false)
  }
  return (
    <li data-request={id} className="space-y-3 py-4">
      <p><strong>{user}</strong> asks for the site <strong className="break-all">{host}</strong>, starting at</p>
      <AddressToOpen url={request.url} host={host} />
      <p className="text-xs text-muted-foreground">
        {pages(request.max_pages)}, {links(request.max_depth)} · {time(request.confirmed_at)} · expires {time(request.expires_at)}
      </p>
      {approved && <p>This site is approved already. Its settings stay, and the numbers of the request are not used.</p>}
      {closed && <p>This site is {request.site_status}. To approve the request, change that on the <AppLink className="underline" href={`/admin/crawler?status=${request.site_status}&q=${encodeURIComponent(host)}`}>Crawler page</AppLink> first.</p>}
      <form ref={form} onSubmit={e => e.preventDefault()} className="space-y-3">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
          {!approved && <>
            <TextField label="Pages" name="max_pages" type="number" required min={1} max={10000} value={most} onChange={setMost} />
            <TextField label="Links deep" type="number" required min={0} max={10} value={depth} onChange={setDepth} />
          </>}
          <div className="sm:col-span-2">
            <TextField label={`Note to ${user} (optional)`} maxLength={500} hint={`${user} can read this`} value={note} onChange={setNote} />
          </div>
        </div>
        <p className="font-medium">
          If you approve, the crawler visits this site, and {user} can read all pages the crawler saved of it, earlier ones included.
        </p>
        {problem && <p role="alert" className="text-danger">{problem.text}</p>}
        <div className="flex flex-wrap gap-2">
          <Button size="sm" type="button" aria-disabled={busy} onClick={() => decide(true)}>Approve<span className="sr-only">: {host} for {user}</span></Button>
          <Button size="sm" type="button" variant="outline" aria-disabled={busy} onClick={() => decide(false)}>Decline<span className="sr-only">: {host} for {user}</span></Button>
        </div>
      </form>
    </li>
  )
}
