import { expect, it } from 'vitest'
import type { Turn } from '../components/ChatTurn'
import { hasSpecialLetters, inOrder, pollDelay, stateOf, type ChatRequest } from './chatRequests'

const JOB = { status: 'done', message: null, reused: false, removed: false, session_id: 5, final_url: 'http://a.test/', fetched_at: null } as const
const SITE = { host: 'a.test', status: 'approved', last_error: null, readable: true, pages_saved: 1, pages_waiting: 2, pages: [] }
const request = (part: Partial<ChatRequest> = {}): ChatRequest => ({
  id: 1, chat_id: 1, kind: 'scrape', url: 'http://a.test/', host: 'a.test', removed: false, origin: 'typed', status: 'draft', created_at: 10,
  confirmed_at: null, expires_at: 99, asked_pages: null, max_pages: null, max_depth: null, approved_pages: null, approved_depth: null,
  kept_settings: false, decided_by: null, note: null, decision_seen: true, already_running: false, job: null, site: null, ...part,
})
const scrape = (job: Partial<NonNullable<ChatRequest['job']>>, part = {}) => request({ status: 'approved', job: { ...JOB, ...job }, ...part })
const crawl = (part = {}) => request({ kind: 'crawl', status: 'approved', site: SITE, ...part })
const turn = (id: number, created_at: number, status = 'answered') => ({ id, created_at, status }) as Turn

it('knows the states of a scrape', () => {
  expect(['queued', 'running', 'done', 'failed', 'cancelled'].map(status => stateOf(scrape({ status } as never)))).toEqual(
    ['scraping', 'scraping', 'saved', 'failed', 'cancelled'])
  expect(stateOf(scrape({ session_id: null, removed: true }))).toBe('page removed')
  expect(stateOf(request({ status: 'approved' }))).toBe('failed') // its job is gone
})

it('tells a stopped card from a stopped scrape', () => {
  expect(stateOf(scrape({ status: 'running' }, { status: 'cancelled', already_running: true }))).toBe('left')
  expect(stateOf(scrape({ status: 'cancelled' }, { status: 'cancelled' }))).toBe('cancelled')
})

it('shows nothing of a request whose page was removed, except a crawl that runs', () => {
  expect(stateOf(request({ removed: true, url: null }))).toBe('removed')
  expect(stateOf(crawl({ removed: true, url: null }))).toBe('crawl')
})

it('asks often only while something is being done', () => {
  expect(pollDelay([turn(1, 1)], [])).toBeNull()
  expect(pollDelay([turn(1, 1, 'running')], [request()])).toBe(1000)
  expect(pollDelay([], [scrape({ status: 'queued' }), request()])).toBe(1000)
  expect([request(), request({ status: 'waiting' }), crawl()].map(r => pollDelay([], [r]))).toEqual([15000, 15000, 15000])
  const over = [scrape({}), request({ status: 'expired' }), request({ status: 'declined' }), crawl({ site: { ...SITE, pages_waiting: 0 } }), crawl({ site: { ...SITE, status: 'paused' } }),
    scrape({ status: 'running' }, { status: 'cancelled', already_running: true })]
  expect(over.map(r => pollDelay([], [r]))).toEqual(over.map(() => null))
})

it('sorts questions and requests by time, the answer before the request made from it', () => {
  const order = inOrder([turn(1, 5), turn(2, 10), turn(3, 20)], [request({ id: 7, created_at: 10 }), request({ id: 8, created_at: 15 })])
  expect(order.map(e => e.turn?.id ?? e.request?.id)).toEqual([1, 2, 7, 8, 3])
})

it('notices letters of other alphabets', () => {
  expect(['a.test', 'xn--80ak6aa92e.test', 'www.xn--80ak6aa92e.test', 'axn--b.test', null].map(hasSpecialLetters)).toEqual([false, true, true, false, false])
})
