import { expect, it } from 'vitest'
import { ApiError } from './api'
import { changesOf } from './installSettings'
import { draftsOf, freeAgain, fromDraft, ownOf, refusal, toDraft, usageText, valuesOf, type OwnLimit, type Usage } from './limits'

const now = new Date(2026, 11, 31, 14, 0, 0)
const at = (...time: [number, number, number, number, number, number]) => new Date(...time).getTime() / 1000
const clock = (...time: [number, number, number, number, number]) => new Date(...time).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })

it('says when a limit is free again, never too early', () => {
  expect(freeAgain(at(2026, 11, 31, 14, 5, 0), now)).toBe(clock(2026, 11, 31, 14, 5))
  expect(freeAgain(at(2026, 11, 31, 14, 5, 1), now)).toBe(clock(2026, 11, 31, 14, 6))
  const midnight = freeAgain(at(2027, 0, 1, 0, 0, 0), now)
  expect(midnight).toContain(clock(2027, 0, 1, 0, 0))
  expect(midnight).toContain(new Date(2027, 0, 1).toLocaleDateString())
})

it('explains a refusal', () => {
  const refused = (status: number, code: string, reset_at?: number | null) => new ApiError(status, { error: 'Reached', code, reset_at })
  expect(refusal(refused(429, 'limit_scrapes_per_hour', at(2026, 11, 31, 14, 5, 0)), now)).toBe(`Reached. You can go on at ${clock(2026, 11, 31, 14, 5)}`)
  expect(refusal(refused(429, 'limit_active_scrapes', null), now)).toBe('Reached')
  expect(refusal(refused(403, 'not_allowed', null), now)).toBe('Reached')
  expect(refusal(refused(429, 'queue_full'), now)).toBe('Reached')
  expect(refusal(new ApiError(0, null), now)).toContain('Cannot reach the server')
  expect(refusal(new Error('Other'), now)).toBe('Other')
})

it('shows the use of every kind of limit', () => {
  const usage = (part: Partial<Usage>): Usage => ({ name: 'scrapes_per_day', limit: 300, used: 40, own: 'default', reset_at: null, ...part })
  expect(usageText(usage({}), now)).toBe('40 of 300 scrapes today')
  expect(usageText(usage({ limit: 'unlimited' }), now)).toBe('40 scrapes today, no limit')
  expect(usageText(usage({ limit: 0 }), now)).toBe('Scrapes a day: none allowed')
  expect(usageText(usage({ limit: 30, reset_at: at(2026, 11, 31, 15, 0, 0) }), now)).toBe(`40 of 30 scrapes today, free again at ${clock(2026, 11, 31, 15, 0)}`)
})

it('gives back every limit as it was, so an unchanged form sends nothing', () => {
  for (const value of [0, 1, 300, 'unlimited', 'default'] as OwnLimit[]) expect(fromDraft(toDraft(value))).toBe(value)
  const own = ownOf([
    { name: 'scrapes_per_hour', limit: 10, used: 0, own: 10 }, { name: 'scrapes_per_day', limit: 'unlimited', used: 0, own: 'unlimited' },
    { name: 'active_scrapes', limit: 5, used: 0, own: 'default' }, { name: 'questions_per_day', limit: 0, used: 0, own: 0 },
  ])
  const drafts = draftsOf(own)
  expect(changesOf(own, valuesOf(drafts))).toEqual({})
  drafts.scrapes_per_hour = { choice: 'default', text: '10' }
  drafts.active_scrapes = { choice: 'number', text: '7' }
  expect(changesOf(own, valuesOf(drafts))).toEqual({ scrapes_per_hour: 'default', active_scrapes: 7 })
})

it('does not take a missing number for "none allowed"', () => {
  expect(fromDraft({ choice: 'number', text: ' ' })).toBeNaN()
})
