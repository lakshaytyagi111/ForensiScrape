import { useCallback, useEffect, useState } from 'react'
import { markFailuresSeen, refreshAlerts } from '../services/alerts'
import api, { ApiError } from '../services/api'
import { refusal } from '../services/limits'
import { watchJob } from '../services/socket'

/** GET /scrap/jobs/<id>/result */
export type ScrapeResult = {
  session_id: number
  final_url: string
  fetched_at: string
  html_content: {
    title: string | null
    redirects: { url: string }[]
    favicon: string | null
    meta_description: string | null
    content: string
  }
  images_data: { images: { url: string; alt: string | null }[] }
  mail: { regular_mails: string[]; maybe_mails: string[] }
  urls: { urls: { url: string; text: string | null }[] }
  crypto_addresses: { crypto_addresses: Record<string, string[]> }
}

const POLL_MS = 2000
const POLL_MS_WHEN_OFFLINE = 5000
const STORAGE_KEY = 'scrape-job'

function remember(jobId: string | null) {
  try {
    if (jobId) sessionStorage.setItem(STORAGE_KEY, jobId)
    else sessionStorage.removeItem(STORAGE_KEY)
  } catch {
    // storage is blocked: only resuming after a page reload is lost
  }
}

function recall() {
  try {
    return sessionStorage.getItem(STORAGE_KEY)
  } catch {
    return null
  }
}

/**
 * Follows one scrape on the server until it ends. The job lives in the server's
 * database, so this survives page reloads, lost connections and server restarts.
 */
export function useScrapeJob() {
  const [jobId, setJobId] = useState<string | null>(recall)
  const [message, setMessage] = useState('')
  const [offline, setOffline] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [result, setResult] = useState<ScrapeResult | null>(null)
  const [reused, setReused] = useState(false)
  const [starting, setStarting] = useState(false)
  const [cancelled, setCancelled] = useState(false)
  const [failedId, setFailedId] = useState<string | null>(null)

  useEffect(() => {
    if (!jobId) return
    let stopped = false
    let checking = false
    let timer: ReturnType<typeof setTimeout> | undefined

    const finish = (failure: string | null) => {
      stopped = true
      remember(null)
      setError(failure)
      setJobId(null)
    }

    const check = async () => {
      if (stopped || checking) return
      checking = true
      clearTimeout(timer)
      let delay = POLL_MS
      try {
        const job = (await api.get(`/api/scrap/jobs/${jobId}`)).data
        if (stopped) return
        setOffline(false)
        setMessage(job.message || '')
        if (job.status === 'done') {
          const page = (await api.get(`/api/scrap/jobs/${jobId}/result`)).data
          if (stopped) return
          setResult(page)
          setReused(Boolean(job.reused))
          finish(null)
        } else if (job.status === 'cancelled') { // here, in another tab, or in the chat
          setCancelled(true)
          finish(null)
        } else if (job.status === 'failed') {
          setFailedId(jobId)
          finish(job.message || 'The scrape failed')
        }
      } catch (e) {
        if (stopped) return
        const status = e instanceof ApiError ? e.status : 0
        if (status >= 400 && status < 500) {
          finish(status === 401 ? 'Your session has ended. Please log in again' : (e as Error).message)
        } else {
          setOffline(true) // the scrape continues on the server; keep asking
          delay = POLL_MS_WHEN_OFFLINE
        }
      } finally {
        checking = false
        if (!stopped) timer = setTimeout(check, delay)
      }
    }

    const unwatch = watchJob(jobId, update => {
      if (stopped) return
      setMessage(update.message)
      if (update.status === 'done' || update.status === 'failed' || update.status === 'cancelled') check()
    })
    check()
    return () => {
      stopped = true
      clearTimeout(timer)
      unwatch()
    }
  }, [jobId])

  // The page shows the failure now, so it needs no alert. In a hidden tab nobody has seen it yet
  useEffect(() => {
    if (!failedId) return
    const seen = () => {
      if (document.hidden) return
      document.removeEventListener('visibilitychange', seen)
      markFailuresSeen([failedId]).catch(() => {}) // then the alert stays, which is no harm
    }
    document.addEventListener('visibilitychange', seen)
    seen()
    return () => document.removeEventListener('visibilitychange', seen)
  }, [failedId])

  const start = useCallback(async (url: string, forceRefresh: boolean) => {
    setStarting(true)
    setError(null)
    setResult(null)
    setCancelled(false)
    setFailedId(null)
    setMessage('Starting…')
    try {
      const res = await api.post('/api/scrap/jobs', {
        url,
        force_refresh: forceRefresh,
      })
      remember(res.data.job_id)
      setJobId(res.data.job_id)
      refreshAlerts() // an older failure of this address is settled
    } catch (e) {
      setError(refusal(e))
    } finally {
      setStarting(false)
    }
  }, [])

  /** Stops it on the server. If it ended before, the next check shows how. Returns whether it was stopped */
  const cancel = useCallback(async () => {
    if (!jobId) return false
    setError(null)
    try {
      const { status } = (await api.post(`/api/scrap/jobs/${jobId}/cancel`)).data
      if (status !== 'cancelled') return false
      remember(null)
      setCancelled(true)
      setJobId(null)
      return true
    } catch (e) {
      setError(`Not cancelled: ${(e as Error).message}`)
      return false
    }
  }, [jobId])

  return { start, starting, cancel, canCancel: jobId !== null, cancelled, busy: starting || jobId !== null, message, offline, error, result, reused }
}
