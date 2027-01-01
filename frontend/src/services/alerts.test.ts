import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { countOf, followAlerts, markFailuresSeen, refreshAlerts, type Alerts } from './alerts'
import { ApiError } from './api'

const NONE: Alerts = { system: [], jobs: [], job_count: 0, watches: 0, requests: [], to_decide: null }
const fetch = vi.fn()
const onAlerts = vi.fn()
const onError = vi.fn()
const answer = (status: number, body: unknown) => () => Promise.resolve(new Response(JSON.stringify(body), { status }))
const wait = (ms: number) => vi.advanceTimersByTimeAsync(ms)

const page = Object.assign(new EventTarget(), { hidden: false })
const hide = (hidden: boolean) => {
  page.hidden = hidden
  page.dispatchEvent(new Event('visibilitychange'))
}
let stop: () => void

beforeEach(() => {
  vi.useFakeTimers()
  vi.resetAllMocks()
  page.hidden = false
  vi.stubGlobal('document', page)
  vi.stubGlobal('fetch', fetch)
  fetch.mockImplementation(answer(200, { data: NONE }))
  stop = followAlerts(onAlerts, onError)
})
afterEach(() => {
  stop()
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

it('asks at once and then every 15 seconds', async () => {
  await wait(0)
  expect(fetch).toHaveBeenCalledTimes(1)
  expect(onAlerts).toHaveBeenLastCalledWith(NONE)
  await wait(14999)
  expect(fetch).toHaveBeenCalledTimes(1)
  await wait(1)
  expect(fetch).toHaveBeenCalledTimes(2)
})

it('does not ask in a hidden tab, and not more often when tabs are changed', async () => {
  await wait(0)
  hide(true)
  await wait(10000)
  hide(false)
  hide(true)
  hide(false)
  await wait(4999)
  expect(fetch).toHaveBeenCalledTimes(1)
  await wait(1)
  expect(fetch).toHaveBeenCalledTimes(2)
  hide(true)
  await wait(600000)
  expect(fetch).toHaveBeenCalledTimes(2)
  hide(false)
  await wait(0)
  expect(fetch).toHaveBeenCalledTimes(3)
})

it('goes on after an error, but not after a 401', async () => {
  fetch.mockRejectedValueOnce(new TypeError('offline')).mockImplementationOnce(answer(401, { error: 'Please log in' }))
  await wait(0)
  expect(onError).toHaveBeenLastCalledWith(expect.objectContaining({ status: 0 }))
  await wait(15000)
  expect(onError.mock.lastCall?.[0]).toBeInstanceOf(ApiError)
  hide(true)
  hide(false)
  refreshAlerts()
  await wait(60000)
  expect(fetch).toHaveBeenCalledTimes(2)
})

it('marks exactly the given failures and then asks again', async () => {
  await wait(0)
  await markFailuresSeen(['a', 'b'])
  await wait(0)
  expect(fetch.mock.calls.map(call => [call[0], call[1].body])).toEqual([
    ['/api/alerts', undefined], ['/api/alerts/jobs/seen', '{"ids":["a","b"]}'], ['/api/alerts', undefined],
  ])
})

it('drops an answer that is older than the last change', async () => {
  await wait(0)
  let late: (answer: Response) => void = () => {}
  fetch.mockImplementationOnce(() => new Promise(resolve => { late = resolve }))
  await wait(15000)
  onAlerts.mockClear()
  refreshAlerts()
  late(new Response(JSON.stringify({ data: { ...NONE, job_count: 9 } })))
  await wait(0)
  expect(onAlerts.mock.calls).toEqual([[NONE]])
})

it('counts everything, also failures that are not in the list', () => {
  expect(countOf(null)).toBe(0)
  expect(countOf({ system: [{ key: 'tor_down', message: '', since: 1 }], jobs: [], job_count: 25, watches: 2, requests: [{ id: 1, chat_id: 1, host: 'a.test', status: 'declined' }], to_decide: null })).toBe(29)
  expect(countOf({ ...NONE, to_decide: { requests: 1, pages: 2, proposals: 3 } })).toBe(6)
})
