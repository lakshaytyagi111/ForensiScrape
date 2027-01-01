import { expect, it } from 'vitest'
import { timeText } from './time'

it('shows the local time and UTC', () => {
  expect(timeText('2027-01-03T10:02:59Z', 'Europe/Berlin')).toBe('3 Jan 2027, 11:02 (10:02 UTC)')
  expect(timeText('2027-01-02T20:00:00Z', 'Asia/Kolkata')).toBe('3 Jan 2027, 01:30 (2 Jan 2027, 20:00 UTC)')
  expect(timeText('2027-01-03T10:02:00Z', 'UTC')).toBe('3 Jan 2027, 10:02 UTC')
  expect(timeText(Date.UTC(2027, 0, 3, 0, 5) / 1000, 'UTC')).toBe('3 Jan 2027, 00:05 UTC')
  expect(timeText('nonsense')).toBe('Time not known')
})
