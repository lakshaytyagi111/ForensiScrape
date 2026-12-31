import { expect, it } from 'vitest'
import { loginPath, safePath } from './loginReturn'

it('returns to a path of this app with its query', () => {
  for (const path of ['/scrap', '/scrap?url=http%3A%2F%2Fa.onion%2F', '/scrap-detail/5/http%3A%2F%2Fa.onion%2Fx', '/crawler?a=1&b=2']) {
    expect(safePath(path)).toBe(path)
  }
})

it('refuses everything that could lead to another site', () => {
  const bad = [
    null, '', 'scrap', '//evil.example', '///evil.example', '/\\evil.example', '\\\\evil.example', '/x\\y', 'https://evil.example/',
    'javascript:alert(1)', 'data:text/html,x', ' /scrap', '/\t/evil.example', '/\n/evil.example', '/.//evil.example', '/x/..//evil.example',
    '/%2e//evil.example',
  ]
  for (const path of bad) expect(safePath(path), String(path)).toBe('/dashboard')
})

it('does not return to the login pages', () => {
  for (const path of ['/', '/login', '/login?next=%2Flogin', '/register', '/setup', '/login/x']) expect(safePath(path)).toBe('/dashboard')
})

it('survives the way through the address bar', () => {
  const path = '/scrap?url=http%3A%2F%2Fa.onion%2F%3Fq%3D1%26r%3D2'
  expect(safePath(new URL(loginPath(path), 'http://app').searchParams.get('next'))).toBe(path)
})
