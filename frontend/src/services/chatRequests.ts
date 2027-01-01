import type { Turn } from '../components/ChatTurn'
import { isActive } from './agents'

/** What GET /chats says the user may ask for */
export type Offer = { scrape: boolean; crawl: boolean; needs_approval: boolean; max_pages: number; max_depth: number }

/**
 * A scrape or a crawl that was asked for in a chat, in the `requests` of GET /chats/<id>. Nothing is opened before the user
 * confirms it. Times are seconds since 1970.
 */
export type ChatRequest = {
  id: number
  chat_id: number
  kind: 'scrape' | 'crawl'
  /** Exactly what will be opened. null if `removed` */
  url: string | null
  host: string | null
  /** The page behind it was hidden or deleted since */
  removed: boolean
  /** answer: from a button under an answer, so a saved page may have put it there */
  origin: 'typed' | 'answer'
  status: 'draft' | 'waiting' | 'approved' | 'declined' | 'cancelled' | 'expired'
  created_at: number
  confirmed_at: number | null
  expires_at: number
  /** What was wished, if that was more than `max_pages` */
  asked_pages: number | null
  max_pages: number | null
  max_depth: number | null
  approved_pages: number | null
  approved_depth: number | null
  /** The site was approved before, so the numbers of the request are not used */
  kept_settings: boolean
  decided_by: string | null
  note: string | null
  decision_seen: boolean
  /** It follows a scrape that something else started, and cannot stop it */
  already_running: boolean
  job: {
    status: 'queued' | 'running' | 'done' | 'failed' | 'cancelled'
    message: string | null
    reused: boolean
    removed: boolean
    session_id: number | null
    final_url: string | null
    fetched_at: string | null
  } | null
  site: {
    host: string
    status: string
    last_error: string | null
    readable: boolean
    pages_saved: number | null
    pages_waiting: number | null
    pages: { id: number; final_url: string; title: string | null }[]
  } | null
  /** Only for administrators, and only for a crawl */
  site_status?: string | null
  crawler_on?: boolean
  /** Only for the others: the crawler is stopped, so nothing happens until an administrator starts it */
  crawl_waits?: boolean
}

export type CardState = 'removed' | 'draft' | 'waiting' | 'declined' | 'cancelled' | 'left' | 'expired' | 'scraping' | 'saved' | 'page removed' | 'failed' | 'crawl'

/** What the card shows. left: only the card was stopped, and the scrape it followed goes on */
export function stateOf({ kind, status, removed, already_running, job }: ChatRequest): CardState {
  if (removed && !(kind === 'crawl' && status === 'approved')) return 'removed'
  if (status === 'cancelled') return already_running ? 'left' : 'cancelled'
  if (status !== 'approved') return status
  if (kind === 'crawl') return 'crawl'
  if (job?.status === 'queued' || job?.status === 'running') return 'scraping'
  if (job?.status === 'cancelled') return 'cancelled'
  if (job?.status !== 'done') return 'failed'
  return job.session_id === null ? 'page removed' : 'saved'
}

const FAST = 1000
const SLOW = 15000

/** When to ask for the chat again: at once while something is being done, slowly while somebody decides. null: nothing can change */
export function pollDelay(turns: Turn[], requests: ChatRequest[]) {
  const states = requests.map(stateOf)
  if (isActive(turns[turns.length - 1]) || states.includes('scraping')) return FAST
  const crawling = requests.some(r => stateOf(r) === 'crawl' && r.site?.status === 'approved' && (r.site.pages_waiting ?? 0) > 0)
  return crawling || states.includes('draft') || states.includes('waiting') ? SLOW : null
}

type Entry = { turn: Turn; request?: undefined } | { request: ChatRequest; turn?: undefined }

/** Questions and requests in the order of the talk */
export function inOrder(turns: Turn[], requests: ChatRequest[]): Entry[] {
  const at = (entry: Entry) => (entry.turn ?? entry.request).created_at
  return [...turns.map(turn => ({ turn })), ...requests.map(request => ({ request }))].sort((a, b) => at(a) - at(b))
}

/** Letters of other alphabets are written as xn-- in an address, because some look like ours */
export const hasSpecialLetters = (host: string | null) => Boolean(host?.split('.').some(part => part.startsWith('xn--')))

export const pages = (n: number) => (n === 1 ? '1 page' : `${n.toLocaleString()} pages`)
export const links = (n: number) => (n === 0 ? 'only the first page and no links' : `up to ${n} ${n === 1 ? 'link' : 'links'} deep`)
