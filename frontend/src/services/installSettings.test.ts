import { expect, it } from 'vitest'
import { changesOf } from './installSettings'

const saved = { registration_open: false, operator_name: 'Lab', operator_contact: '', abuse_contact: 'x', purpose: '' }

it('sends only what differs, also an emptied text and a false', () => {
  expect(changesOf(saved, saved)).toEqual({})
  expect(changesOf(saved, { ...saved, abuse_contact: '', operator_contact: 'c' })).toEqual({ abuse_contact: '', operator_contact: 'c' })
  expect(changesOf({ ...saved, registration_open: true }, saved)).toEqual({ registration_open: false })
})
