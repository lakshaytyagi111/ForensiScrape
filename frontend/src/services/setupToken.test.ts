import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { forgetToken, takeToken } from './setupToken'

const location = { pathname: '', hash: '' }
const replaceState = vi.fn((_state: unknown, _title: string, path: string) => Object.assign(location, { pathname: path, hash: '' }))
const open = (pathname: string, hash: string) => Object.assign(location, { pathname, hash })

beforeEach(() => {
  replaceState.mockClear()
  vi.stubGlobal('window', { location, history: { replaceState } })
  forgetToken()
})
afterEach(() => vi.unstubAllGlobals())

it('takes the token out of the address and keeps it in memory', () => {
  open('/setup', '#abc-DEF_123')
  expect(takeToken()).toBe('abc-DEF_123')
  expect(replaceState).toHaveBeenCalledWith(null, '', '/setup')
  expect(takeToken()).toBe('abc-DEF_123')
  forgetToken()
  expect(takeToken()).toBe('')
})

it('replaces the token when another link is opened', () => {
  open('/setup/', '#first')
  takeToken()
  open('/setup', '#second')
  expect(takeToken()).toBe('second')
})

it('drops what cannot be part of a token, but cleans the address anyway', () => {
  open('/setup', '#abc.')
  expect(takeToken()).toBe('abc')
  open('/setup', '#%20')
  expect(takeToken()).toBe('')
  expect(location.hash).toBe('')
})

it('leaves other pages alone', () => {
  open('/docs', '#abc')
  expect(takeToken()).toBe('')
  expect(replaceState).not.toHaveBeenCalled()
})
