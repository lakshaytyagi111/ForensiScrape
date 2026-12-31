import { describe, expect, it } from 'vitest'
import { cleanTitle, hostOf } from './utils'

describe('cleanTitle', () => {
  it('keeps every script and joined emoji', () => {
    for (const title of ['Привет мир', '暗网市场', 'سوق', '👨‍👩‍👧 Shop', '!?']) expect(cleanTitle(title)).toBe(title)
  })
  it('removes control and direction characters', () => {
    expect(cleanTitle('a\u0000b\u0007c\u009d')).toBe('abc')
    expect(cleanTitle('\u202Efdp.exe\u202C \u2066x\u2069\u200F')).toBe('fdp.exe x')
  })
  it('turns line breaks and tabs into one space', () => expect(cleanTitle('  a\r\n\t b ')).toBe('a b'))
  it('is empty when nothing visible is left', () => {
    for (const title of [undefined, null, '', ' \n', '\u200B\u202E', '\u0001']) expect(cleanTitle(title)).toBe('')
  })
})

describe('hostOf', () => {
  it('gives the host with a port', () => expect(hostOf('http://abc.onion:8080/x?y#z')).toBe('abc.onion:8080'))
  it('does not show the name before an @ as the host', () => expect(hostOf('http://bank.example@evil.onion/')).toBe('evil.onion'))
  it('gives back what is not an address', () => {
    expect(hostOf('not an address')).toBe('not an address')
    expect(hostOf(undefined)).toBe('')
  })
})
