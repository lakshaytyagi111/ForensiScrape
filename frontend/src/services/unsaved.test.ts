import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { askBeforeLeaving, confirmLeaving, forgetUnsaved, mayLeave, mayOpenNewAddress } from './unsaved'

const confirm = vi.fn<(question: string) => boolean>()
const pushState = vi.fn()
const location = { href: '', pathname: '' }
let events: EventTarget

const open = (path: string) => Object.assign(location, { href: `http://app${path}`, pathname: path })
const closeWindow = () => {
  const event = new Event('beforeunload', { cancelable: true })
  events.dispatchEvent(event)
  return event.defaultPrevented
}

beforeEach(() => {
  vi.resetAllMocks()
  events = new EventTarget()
  vi.stubGlobal('window', Object.assign(events, { confirm, location, history: { pushState } }))
  forgetUnsaved()
  open('/investigator')
})
afterEach(() => vi.unstubAllGlobals())

it('asks nothing when nothing is unsaved', () => {
  open('/scrap')
  expect(mayLeave()).toBe(true)
  expect(mayOpenNewAddress()).toBe(true)
  expect(closeWindow()).toBe(false)
  expect(confirm).not.toHaveBeenCalled()
})

it('stays when the user says no, and asks again the next time', () => {
  askBeforeLeaving('Leave?')
  confirm.mockReturnValue(false)
  expect(mayLeave()).toBe(false)
  expect(mayLeave()).toBe(false)
  expect(confirm).toHaveBeenCalledTimes(2)
  expect(confirm).toHaveBeenCalledWith('Leave?')
})

it('asks only once when the user says yes', () => {
  askBeforeLeaving('Leave?')
  confirm.mockReturnValue(true)
  expect(mayLeave()).toBe(true)
  open('/scrap')
  expect(mayOpenNewAddress()).toBe(true)
  expect(closeWindow()).toBe(false)
  expect(confirm).toHaveBeenCalledTimes(1)
})

it('puts the address back when a new one is refused', () => {
  askBeforeLeaving('Leave?')
  confirm.mockReturnValue(false)
  open('/scrap')
  expect(mayOpenNewAddress()).toBe(false)
  expect(pushState).toHaveBeenCalledWith({}, '', 'http://app/investigator')
})

it('does not ask when the page stays the same', () => {
  askBeforeLeaving('Leave?')
  expect(mayOpenNewAddress()).toBe(true)
  expect(confirm).not.toHaveBeenCalled()
})

it('still protects the text after a confirmed logout that failed', () => {
  askBeforeLeaving('Leave?')
  confirm.mockReturnValue(true)
  expect(confirmLeaving()).toBe(true)
  expect(closeWindow()).toBe(true)
  expect(mayLeave()).toBe(true)
  expect(confirm).toHaveBeenCalledTimes(2)
})

it('ends with the returned function', () => {
  const stop = askBeforeLeaving('Leave?')
  expect(closeWindow()).toBe(true)
  stop()
  expect(closeWindow()).toBe(false)
  expect(mayLeave()).toBe(true)
  expect(confirm).not.toHaveBeenCalled()
})
