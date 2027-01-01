import { expect, it } from 'vitest'

// Opening a scraped address in the normal browser shows the investigator's own address to the site.
// So every link is to a page of this app, and an address inside one is a parameter: encodeURIComponent(address)

const FILES = import.meta.glob(['./**/*.{ts,tsx}', '!./**/*.test.ts'], { query: '?raw', import: 'default', eager: true }) as Record<string, string>

/** Links whose target comes from a caller or from our own docs. Their callers are checked too */
const PASSED_ON: Record<string, string[]> = {
  './components/AppLink.tsx': ['href'],
  './components/Sidebar.tsx': ['to'], // its own list of pages
  './components/Header.tsx': ['guideOf(path)'],
  './components/Markdown.tsx': ['resolve(href)', 'href'], // our own texts only, see USES_MARKDOWN
  './pages/Docs.tsx': ['addressOf(p)', 'addressOf(ORDER[at - 1])', 'addressOf(ORDER[at + 1])'],
}
const USES_MARKDOWN = ['./pages/Docs.tsx', './pages/Legal.tsx']
const FORBIDDEN = /window\.open|\bopen\(\s*['"`]|location\s*=[^=]|location\.href\s*=[^=]|location\.replace\(|dangerouslySetInnerHTML|srcDoc|<(img|iframe|embed|object|video|audio|source)\b|\b(src|action|formAction|xlinkHref)=\{/

/** The text between the bracket at `start` and the one that closes it */
function inside(text: string, start: number) {
  let depth = 0
  for (let i = start; i < text.length; i++) {
    if ('{('.includes(text[i])) depth++
    if ('})'.includes(text[i]) && --depth === 0) return text.slice(start + 1, i)
  }
  throw new Error('No closing bracket')
}

function withoutEncoded(code: string) {
  for (let at = code.indexOf('encodeURIComponent('); at >= 0; at = code.indexOf('encodeURIComponent(')) {
    const open = at + 'encodeURIComponent'.length
    code = code.slice(0, at) + 'SAFE' + code.slice(open + inside(code, open).length + 2)
  }
  return code
}

function problems(file: string, code: string) {
  const found = [...code.matchAll(new RegExp(FORBIDDEN, 'g'))].map(m => m[0])
  for (const m of code.matchAll(/\b(?:href=|location\.assign\()/g)) {
    const at = m.index + m[0].length
    if (/["']/.test(code[at])) {
      if (!/^["'](\/(?!\/)|#)/.test(code.slice(at))) found.push(code.slice(at, at + 60))
      continue
    }
    const target = m[0] === 'href=' ? inside(code, at) : inside(code, at - 1)
    if (PASSED_ON[file]?.includes(target) || target === 'loginPath()') continue
    // Left are our own texts, with one of them chosen by a condition. Each starts with one slash or with our own API
    const rest = withoutEncoded(target).replace(/^[\w.]+ \?/, '')
    const texts = [...rest.matchAll(/`([^`]*)`|'([^']*)'|"([^"]*)"/g)].map(t => t[1] ?? t[2] ?? t[3])
    const onlyTexts = /^[\s:]*$/.test(rest.replace(/`[^`]*`|'[^']*'|"[^"]*"/g, ''))
    const own = texts.length > 0 && texts.every(t => /^(\$\{BASE\})?\/(?!\/|\$)/.test(t) || t === '/${to}')
    const raw = texts.some(t => /\$\{[^}]*(url|value|address|link|host|title)[^}]*\}/i.test(t))
    if (!onlyTexts || !own || raw) found.push(target)
  }
  return found
}

it('has no scraped address in a link', () => {
  expect(Object.keys(FILES).length).toBeGreaterThan(40)
  for (const [file, code] of Object.entries(FILES)) expect(problems(file, code), file).toEqual([])
})

it('gives Markdown, which makes links, only our own texts', () => {
  const users = Object.keys(FILES).filter(file => /<Markdown\b/.test(FILES[file]))
  expect(users.sort()).toEqual(USES_MARKDOWN)
  expect(Object.keys(FILES).filter(file => FILES[file].includes('react-markdown'))).toEqual(['./components/Markdown.tsx'])
})

it('notices the mistakes it is for', () => {
  const bad = [
    'window.open(site.url)', '<a href={site.final_url}>', '<a href={site.host}>', '<a href={ok ? "/x" : site.host}>', '<a href={isWebUrl(u.url) ? u.url : "/x"}>', '<a href={`${u.url}`}>', '<a href={`/${u.url}`}>',
    '<a href={`//${host}`}>', '<a href={`/go/${page.url}`}>', '<a href={`/scrap?url=${a.value}`}>', '<a href="https://example.com">', 'window.location.assign(page.url)',
    'window.location.href = page.url', '<img src={image.image_url} />', '<div dangerouslySetInnerHTML={x} />',
  ]
  for (const code of bad) expect(problems('./x.tsx', code), code).not.toEqual([])
  const good = ['<a href="/docs">', '<a href="#main">', '<a href={`/scrap-detail/${id}/${encodeURIComponent(page.final_url)}`}>', '<a href={`/scrap?url=${encodeURIComponent(a.value)}`}>']
  for (const code of good) expect(problems('./x.tsx', code), code).toEqual([])
})
