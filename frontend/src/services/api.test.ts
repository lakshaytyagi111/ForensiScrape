import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import api, { ApiError, listen } from './api'

const fetch = vi.fn()
const seen = { unauthorized: vi.fn(), updating: vi.fn() }
const answer = (status: number, body: unknown) => () => Promise.resolve(new Response(JSON.stringify(body), { status }))
const NOW = { message: 'Being updated', failed: false }
const UPDATING = answer(503, { success: false, error: 'Being updated', code: 'updating' })
let stop: () => void

beforeEach(() => {
  vi.useFakeTimers()
  vi.resetAllMocks()
  vi.stubGlobal('fetch', fetch)
  stop = listen(seen)
})
afterEach(() => {
  stop()
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

it('waits for the end of an update and then sends the same request again', async () => {
  fetch.mockImplementationOnce(UPDATING).mockImplementationOnce(UPDATING).mockImplementationOnce(answer(201, { data: 1 }))
  const result = api.post('/api/x', { a: 1 })
  await vi.advanceTimersByTimeAsync(0)
  expect(seen.updating).toHaveBeenLastCalledWith(NOW)
  await vi.advanceTimersByTimeAsync(6000)
  expect(await result).toEqual({ data: 1 })
  expect(fetch).toHaveBeenCalledTimes(3)
  expect(fetch.mock.calls[2][1].body).toBe('{"a":1}')
  expect(seen.updating).toHaveBeenLastCalledWith(null)
  expect(seen.unauthorized).not.toHaveBeenCalled()
})

it('says when an update has failed, and still goes on once it is repaired', async () => {
  fetch.mockImplementationOnce(answer(503, { error: 'Failed', code: 'updating', failed: true })).mockImplementationOnce(answer(200, { data: 1 }))
  const result = api.get('/api/x')
  await vi.advanceTimersByTimeAsync(0)
  expect(seen.updating).toHaveBeenLastCalledWith({ message: 'Failed', failed: true })
  await vi.advanceTimersByTimeAsync(3000)
  expect(await result).toEqual({ data: 1 })
})

it('does not repeat after another 503: the change may have been made', async () => {
  fetch.mockImplementation(answer(503, { error: 'Unavailable' }))
  await expect(api.post('/api/x')).rejects.toMatchObject({ status: 503, code: undefined })
  expect(fetch).toHaveBeenCalledTimes(1)
})

it('ends the message when the server goes away during an update', async () => {
  fetch.mockImplementationOnce(UPDATING).mockRejectedValueOnce(new TypeError('offline'))
  const result = expect(api.get('/api/x')).rejects.toMatchObject({ status: 0 })
  await vi.advanceTimersByTimeAsync(3000)
  await result
  expect(seen.updating).toHaveBeenLastCalledWith(null)
})

it('reports a 401 and still gives the error to the page', async () => {
  fetch.mockImplementation(answer(401, { errors: ['Current password is incorrect'] }))
  const error = await api.post('/api/change_password').catch(e => e)
  expect(error).toBeInstanceOf(ApiError)
  expect(error.reasons).toEqual(['Current password is incorrect'])
  expect(seen.unauthorized).toHaveBeenCalledTimes(1)
})

it('gives the code of an error', async () => {
  fetch.mockImplementation(answer(409, { error: 'Enter who', code: 'operator_missing' }))
  await expect(api.post('/api/admin/users')).rejects.toMatchObject({ status: 409, code: 'operator_missing', message: 'Enter who' })
})
