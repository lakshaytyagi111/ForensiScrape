import api, { ApiError } from './api'

/** Answer of GET /alerts. Times are seconds since 1970 */
export type Alerts = {
  /** Calculated for each answer: a problem that is over is simply missing. `since` of pages_expire is when it starts */
  system: { key: string; message: string; since: number | null }[]
  /** The newest failed scrapes of this user. `job_count` counts all of them */
  jobs: { id: string; url: string; message: string | null; failed_at: number }[]
  job_count: number
  /** Crawl requests of this user that an administrator decided, until the chat showed it */
  requests: { id: number; chat_id: number; host: string | null; status: 'approved' | 'declined' }[]
  /** New results of watches */
  watches: number
  /** What waits for an administrator: crawl requests, reported pages, proposals of agents. null for the others */
  to_decide: { requests: number; pages: number; proposals: number } | null
}

export const decisions = ({ to_decide: d }: Alerts) => (d ? d.requests + d.pages + d.proposals : 0)

const POLL_MS = 15000

export const countOf = (alerts: Alerts | null) => (alerts ? alerts.system.length + alerts.job_count + alerts.watches + alerts.requests.length + decisions(alerts) : 0)

let askNow: (() => void) | null = null

/** After something changed the alerts, such as a dismissed one */
export const refreshAlerts = () => askNow?.()

/** Only what the user has really seen: another failure may have arrived meanwhile. 1 to 50 ids */
export async function markFailuresSeen(ids: string[]) {
  await api.post('/api/alerts/jobs/seen', { ids })
  refreshAlerts()
}

/**
 * Asks now and every 15 seconds, but not in a hidden tab, and never again after a 401. For App, so that there is
 * one loop for all pages. Returns a function that ends it.
 */
export function followAlerts(onAlerts: (alerts: Alerts) => void, onError: (error: unknown) => void) {
  let stopped = false
  let asking = false
  let again = false
  let last = 0
  let timer: ReturnType<typeof setTimeout> | undefined

  const plan = () => {
    clearTimeout(timer)
    if (stopped || asking || document.hidden) return
    const left = last + POLL_MS - Date.now()
    timer = setTimeout(ask, Math.min(POLL_MS, Math.max(0, left))) // the clock of the computer may be set back
  }
  const ask = async () => {
    clearTimeout(timer)
    if (stopped) return
    if (asking) {
      again = true
      return
    }
    asking = true
    do {
      again = false
      try {
        const alerts = (await api.get('/api/alerts')).data
        if (!stopped && !again) onAlerts(alerts) // if it was asked again meanwhile, this answer is old
      } catch (e) {
        if (!stopped) onError(e)
        if (e instanceof ApiError && e.status === 401) stop()
      }
    } while (again && !stopped)
    asking = false
    last = Date.now()
    plan()
  }
  const stop = () => {
    stopped = true
    clearTimeout(timer)
    document.removeEventListener('visibilitychange', plan)
    if (askNow === ask) askNow = null
  }

  document.addEventListener('visibilitychange', plan)
  askNow = ask
  plan()
  return stop
}
