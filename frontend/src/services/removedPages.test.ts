import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { changedText, decisionText, deletePages, getRemoved, hidePages, isWaiting, reasonText, type RemovedPage } from './removedPages'

const page = (id: number, part: Partial<RemovedPage> = {}): RemovedPage => ({
  id, state: 'hidden', reason: 'report', host: 'a.test', hidden_by: 'ben', hidden_at: 1, decided_by: null, decided_at: null, on_hold: false, hold_cases: [], ...part,
})
const decided = { decided_by: 'ann', decided_at: 2 }
const fetch = vi.fn()
const answer = (status: number, body: unknown) => () => Promise.resolve(new Response(JSON.stringify(body), { status }))
const sent = () => fetch.mock.calls.map(([path, options]) => [path, options.body && JSON.parse(options.body)])

beforeEach(() => {
  vi.resetAllMocks()
  vi.stubGlobal('fetch', fetch)
})
afterEach(() => vi.unstubAllGlobals())

/** A server with these hidden pages, in its order: those that wait first */
const serve = (all: RemovedPage[]) => fetch.mockImplementation((path: string) => {
  const offset = Number(/offset=(\d+)/.exec(path)?.[1])
  const data = { pages: all.slice(offset, offset + 50), more: all.length > offset + 50, waiting: all.filter(isWaiting).length }
  return answer(200, { data })()
})
const many = (n: number, from: number, part = {}) => Array.from({ length: n }, (_, i) => page(from + i, part))

it('tells reports that wait from pages that stay hidden, on every page of the list', async () => {
  serve([...many(60, 1), ...many(70, 100, decided)])
  const ids = async (filter: 'waiting' | 'hidden', start: number) => {
    const { pages, more } = await getRemoved(filter, start)
    return [pages.length, pages[0].id, more]
  }
  expect(await ids('waiting', 0)).toEqual([50, 1, true])
  expect(await ids('waiting', 50)).toEqual([10, 51, false])
  expect(await ids('hidden', 0)).toEqual([50, 100, true])
  expect(await ids('hidden', 50)).toEqual([20, 150, false])
})

it('counts only undecided reports as waiting', () => {
  expect([page(1), page(1, decided), page(1, { reason: 'blocklist' }), page(1, { state: 'kept' })].map(isWaiting)).toEqual([true, false, false, false])
})

it('says who hid a page and who decided', () => {
  expect(reasonText(page(1))).toBe('Reported by ben')
  expect(reasonText(page(1, { reason: 'blocked_site', hidden_by: null }))).toBe('Its site is blocked')
  expect(decisionText(page(1))).toBe('')
  expect(decisionText(page(1, decided))).toBe('Kept hidden by ann')
  expect(decisionText(page(1, { ...decided, state: 'kept' }))).toBe('Shown again by ann')
  expect(decisionText(page(1, { ...decided, state: 'deleted' }))).toBe('Deletion ordered by ann')
})

it('names copies that were decided too', () => {
  expect(changedText([7], 1, 'stays hidden', 'stay hidden')).toBe('Page 7 stays hidden.')
  expect(changedText([7], 2, 'stays hidden', 'stay hidden')).toBe('Page 7 stays hidden. The same applies to 1 copy or other version of it.')
  expect(changedText([7, 8], 5, 'stays hidden', 'stay hidden')).toBe('2 pages stay hidden. The same applies to 3 copies and other versions of them.')
})

it('asks for the number first and sends one only if it is given', async () => {
  fetch.mockImplementationOnce(answer(409, { error: 'x', code: 'confirm', pages: 3, held: [9] }))
  expect(await deletePages([1, 2])).toEqual({ ask: { pages: 3, held: [9] } })
  expect(sent()).toEqual([['/api/admin/removed/delete', { ids: [1, 2] }]])
})

it('does not send a changed number by itself', async () => {
  fetch.mockImplementationOnce(answer(409, { error: 'x', code: 'confirm', pages: 4, held: [] }))
  expect(await deletePages([1, 2], 3)).toEqual({ ask: { pages: 4, held: [] } })
  expect(sent()).toEqual([['/api/admin/removed/delete', { ids: [1, 2], confirm: 3 }]])
})

it('passes other refusals on', async () => {
  fetch.mockImplementationOnce(answer(409, { error: 'A case on hold uses these pages: 1', code: 'on_hold' }))
  await expect(deletePages([1], 1)).rejects.toMatchObject({ code: 'on_hold' })
})

it('says which state was on the screen when pages are hidden', async () => {
  fetch.mockImplementation(answer(200, { data: { changed: 3 } }))
  expect(await hidePages([page(1), page(2, { state: 'kept' })])).toBe(3)
  expect(sent()).toEqual([['/api/admin/removed/hide', { ids: [1, 2], seen: { 1: 'hidden', 2: 'kept' } }]])
})
