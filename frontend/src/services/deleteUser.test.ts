import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { deleteUser } from './deleteUser'

const fetch = vi.fn()
const answer = (status: number, body: unknown) => fetch.mockResolvedValue(new Response(JSON.stringify(body), { status }))
const sent = () => fetch.mock.calls.map(([path, options]) => [options.method, path, JSON.parse(options.body)])
beforeEach(() => {
  vi.resetAllMocks()
  vi.stubGlobal('fetch', fetch)
})
afterEach(() => vi.unstubAllGlobals())

it('asks first, without a name', async () => {
  answer(409, { success: false, error: 'x', code: 'confirm', username: 'ben', cases: 1, chats: 2, pages: 3 })
  expect(await deleteUser(4)).toEqual({ username: 'ben', cases: 1, chats: 2, pages: 3 })
  expect(sent()).toEqual([['DELETE', '/api/admin/users/4', {}]])
})

it('sends the name that was typed', async () => {
  answer(202, { success: true, data: { deleting: true } })
  expect(await deleteUser(4, 'ben')).toBeNull()
  expect(sent()).toEqual([['DELETE', '/api/admin/users/4', { confirm: 'ben' }]])
})

it('does not take a hold for a question', async () => {
  answer(409, { success: false, error: 'ben has cases on hold: 7', code: 'on_hold', cases: [7] })
  await expect(deleteUser(4, 'ben')).rejects.toThrow('ben has cases on hold: 7')
})
