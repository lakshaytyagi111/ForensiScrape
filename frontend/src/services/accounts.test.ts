import { expect, it } from 'vitest'
import { isThisComputer, loginState, QUESTIONS, setupLink } from './accounts'
import type { Account } from './accounts'

const account = (part: Partial<Account> = {}): Account => ({
  id: 2, username: 'anna', email: null, role: 'user', is_active: true, has_password: true, deleting: false, link_expires_at: null, created_at: 0, limits: [], ...part,
})

it('says what is special about a login', () => {
  expect(loginState(account({ is_active: false, has_password: false, deleting: true }))?.text).toMatch(/^Being deleted/)
  expect(loginState(account(), 100)).toBeNull()
  expect(loginState(account({ is_active: false, has_password: false }), 100)?.text).toBe('Deactivated')
  expect(loginState(account({ has_password: false }), 100)?.text).toContain('Make a setup link')
  expect(loginState(account({ has_password: false, link_expires_at: 200 }), 100)).toEqual({ text: 'No password yet. Setup link until', until: 200 })
  expect(loginState(account({ link_expires_at: 200 }), 100)).toEqual({ text: 'Unused setup link until', until: 200 })
})

it('does not show a link of the past as one that works', () => {
  expect(loginState(account({ has_password: false, link_expires_at: 100 }), 100)).toEqual({ text: 'No password yet. Link expired' })
  expect(loginState(account({ link_expires_at: 99 }), 100)).toBeNull()
})

it('warns that an older role cannot be given back', () => {
  expect(QUESTIONS.makeAdmin(account({ role: 'LEA' }))).toContain('LEA is lost')
  expect(QUESTIONS.makeAdmin(account())).not.toContain('lost')
})

it('says that a new link ends the password only if there is one', () => {
  expect(QUESTIONS.newLink(account())).toContain('password and all their sessions end now')
  expect(QUESTIONS.newLink(account({ has_password: false }))).not.toContain('sessions')
})

it('puts the token where no server sees it', () => {
  const link = new URL(setupLink('https://app.example', 'a-b_c'))
  expect([link.pathname, link.search, link.hash]).toEqual(['/setup', '', '#a-b_c'])
})

it('knows addresses that work only on this computer', () => {
  for (const host of ['localhost', '127.0.0.1', '127.1.2.3', '[::1]', 'app.localhost']) expect(isThisComputer(host), host).toBe(true)
  for (const host of ['192.168.1.5', 'localhost.example', 'app.example', '10.127.0.1']) expect(isThisComputer(host), host).toBe(false)
})
