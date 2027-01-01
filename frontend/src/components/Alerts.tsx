import { useEffect, useRef, useState } from 'react'
import { Bell, X } from 'lucide-react'
import type { useAlerts } from '../hooks/useAlerts'
import { countOf, decisions, markFailuresSeen, refreshAlerts, type Alerts } from '../services/alerts'
import AppLink from './AppLink'
import CopyButton from './CopyButton'
import LoadFailed from './LoadFailed'
import { Button } from './ui/button'

type State = ReturnType<typeof useAlerts>

const many = (n: number, one: string, more: string) => `${n.toLocaleString()} ${n === 1 ? one : more}`
const time = (seconds: number) => new Date(seconds * 1000).toLocaleString()

const begin = ({ key, since }: Alerts['system'][number]) => since !== null && `${key === 'pages_expire' ? 'from' : 'since'} ${time(since)}`

/** Problems of the system, on every page and until they are over */
export function AlertBanner({ alerts, unreachable, torBack }: State) {
  const lines = alerts?.system ?? []
  return (
    <div role="status" className="max-h-40 shrink-0 overflow-y-auto text-sm">
      {unreachable ? (
        // What was known before may be over by now
        <p className={PROBLEM}>The app does not answer. If it runs on this computer, start it again (on Windows: double-click start.cmd). This page continues when it is back.</p>
      ) : (
        lines.map(problem => (
          <p key={problem.key} className={PROBLEM}>
            {problem.message}{problem.since !== null && ` (${begin(problem)})`} <ProblemLink of={problem.key} />
          </p>
        ))
      )}
      {torBack && !unreachable && <p className="border-b bg-green-50 px-4 py-2 text-green-900 dark:bg-green-950 dark:text-green-100">Tor works again.</p>}
    </div>
  )
}
const PROBLEM = 'border-b bg-amber-50 px-4 py-2 text-amber-950 dark:bg-amber-950 dark:text-amber-50'

function ProblemLink({ of }: { of: string }) {
  if (of === 'tor_down') return <AppLink className="underline" href="/docs/using/alerts">What this means</AppLink>
  if (of === 'pages_expire') return <AppLink className="underline" href="/pages">Open your pages</AppLink>
  if (of === 'blocklist_missing') return <AppLink className="underline" href="/admin/settings">Open the settings to load it</AppLink>
  if (of === 'crawler_paused') return <AppLink className="underline" href="/admin/crawler">Open the crawler</AppLink>
  if (of === 'agents') return <AppLink className="underline" href="/admin/agents">Open the agents</AppLink>
  return null
}

/** The bell in the header, and the list it opens */
export function AlertBell({ alerts, error, unreachable }: State) {
  const dialog = useRef<HTMLDialogElement>(null)
  const heading = useRef<HTMLHeadingElement>(null)
  const button = useRef<HTMLButtonElement>(null)
  const openedAt = useRef('')
  const [failure, setFailure] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const count = countOf(alerts)
  const jobs = alerts?.jobs ?? []

  useEffect(() => {
    // Every link of the app sends this event, also one to the page that is already open
    const close = () => dialog.current?.close()
    window.addEventListener('popstate', close)
    return () => window.removeEventListener('popstate', close)
  }, [])

  const dismiss = async (ids: string[]) => {
    if (busy) return
    setBusy(true)
    setFailure(null)
    try {
      await markFailuresSeen(ids)
      heading.current?.focus() // the button disappears with its entry
    } catch (e) {
      setFailure((e as Error).message)
    }
    setBusy(false)
  }

  return (
    <>
      <button
        ref={button}
        onClick={() => { setFailure(null); openedAt.current = window.location.pathname; dialog.current?.showModal(); heading.current?.focus() }}
        className="flex items-center gap-1 rounded-md p-2 transition-colors hover:bg-neutral-100 dark:hover:bg-neutral-800"
        aria-label={count ? `Alerts, ${count} new` : 'Alerts'}
        aria-haspopup="dialog"
      >
        <Bell className="h-4 w-4 text-neutral-600 dark:text-neutral-400" />
        {count > 0 && <span className="rounded-full bg-red-700 px-1.5 text-xs font-medium text-white">{count > 99 ? '99+' : count}</span>}
      </button>
      <span role="status" className="sr-only">{count > 0 && `${count} new ${count === 1 ? 'alert' : 'alerts'}`}</span>

      <dialog
        ref={dialog}
        aria-label="Alerts"
        // On another page the focus belongs to its heading
        onClose={() => { if (window.location.pathname === openedAt.current) button.current?.focus() }}
        onClick={e => { if (e.target === e.currentTarget) e.currentTarget.close() }} // the area beside it
        className="m-0 ml-auto h-dvh max-h-none w-96 max-w-full overflow-y-auto bg-neutral-50 text-neutral-900 [overflow-wrap:anywhere] backdrop:bg-black/50 dark:bg-neutral-950 dark:text-neutral-50"
      >
        <div className="space-y-5 p-4 text-sm">
          <div className="flex items-center justify-between">
            <h2 ref={heading} tabIndex={-1} className="text-lg font-semibold outline-none">Alerts</h2>
            <button onClick={() => dialog.current?.close()} className="rounded-md p-1 hover:bg-neutral-100 dark:hover:bg-neutral-800" aria-label="Close alerts">
              <X className="h-5 w-5" />
            </button>
          </div>

          {error !== null && <LoadFailed what="the newest alerts" error={error} onRetry={refreshAlerts} />}
          {!alerts && error === null && <p className="text-muted-foreground">Loading…</p>}
          {alerts && count === 0 && <p className="text-muted-foreground">Nothing new.</p>}

          {alerts && alerts.system.length > 0 && !unreachable && (
            <section className="space-y-2">
              <h3 className="font-medium">Problems now</h3>
              {alerts.system.map(problem => (
                <p key={problem.key}>
                  {problem.message} <ProblemLink of={problem.key} />
                  {problem.since !== null && <span className="block text-xs text-muted-foreground">{begin(problem)}</span>}
                </p>
              ))}
            </section>
          )}

          {alerts?.to_decide && decisions(alerts) > 0 && (
            <section className="space-y-2">
              <h3 className="font-medium">Waits for your decision</h3>
              {alerts.to_decide.requests > 0 && <p><AppLink className="underline" href="/admin/crawler/requests">{many(alerts.to_decide.requests, 'crawl request', 'crawl requests')}</AppLink></p>}
              {alerts.to_decide.pages > 0 && <p><AppLink className="underline" href="/admin/pages">{many(alerts.to_decide.pages, 'reported page', 'reported pages')}</AppLink></p>}
              {alerts.to_decide.proposals > 0 && <p><AppLink className="underline" href="/admin/agents">{many(alerts.to_decide.proposals, 'proposal of an agent', 'proposals of agents')}</AppLink></p>}
            </section>
          )}

          {alerts && alerts.watches > 0 && (
            <section className="space-y-2">
              <h3 className="font-medium">Your watches</h3>
              <p>
                {alerts.watches} new {alerts.watches === 1 ? 'result' : 'results'}.{' '}
                <AppLink className="underline" href="/watches">Open the watches</AppLink>
              </p>
            </section>
          )}

          {alerts && alerts.requests.length > 0 && (
            <section className="space-y-2">
              <h3 className="font-medium">Your crawl requests</h3>
              {alerts.requests.map(request => (
                <p key={request.id}>
                  Your crawl request{request.host && <> for {request.host}</>} was {request.status}.{' '}
                  <AppLink className="underline" href={`/chat/${request.chat_id}`}>Open the chat</AppLink>
                </p>
              ))}
            </section>
          )}

          {alerts && alerts.job_count > 0 && (
            <section className="space-y-2">
              <h3 className="font-medium">Failed scrapes ({alerts.job_count})</h3>
              {failure && <p role="alert" className="text-danger">Not dismissed: {failure}</p>}
              {jobs.length > 1 && (
                <Button size="sm" variant="secondary" aria-disabled={busy} onClick={() => dismiss(jobs.map(job => job.id))}>Dismiss these {jobs.length}</Button>
              )}
              <ul className="divide-y">
                {jobs.map(job => (
                  <li key={job.id} className="space-y-1 py-3">
                    <p className="break-all">{job.url}</p>
                    <p>{job.message || 'The scrape failed'}</p>
                    <p className="text-xs text-muted-foreground">{time(job.failed_at)}</p>
                    <div className="flex flex-wrap items-center gap-3">
                      <AppLink className="underline" href={`/pages?url=${encodeURIComponent(job.url)}`}>Try again</AppLink>
                      <CopyButton value={job.url} label="Copy address" />
                      <Button size="sm" variant="secondary" aria-disabled={busy} onClick={() => dismiss([job.id])}>Dismiss</Button>
                    </div>
                  </li>
                ))}
              </ul>
              {alerts.job_count > jobs.length && <p className="text-xs text-muted-foreground">Only the newest {jobs.length} are shown.</p>}
            </section>
          )}
        </div>
      </dialog>
    </>
  )
}
