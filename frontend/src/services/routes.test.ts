import { expect, it } from 'vitest'
import { guideOf, movedTo, numberIn, titleOf } from './routes'

it('opens old addresses at their new place', () => {
  const moved: [string, string, string][] = [
    ['/', '', '/pages'], ['/dashboard', '', '/pages'], ['/my-scraps', '', '/pages'], ['/api-keys', '', '/pages'], ['/scrap', '', '/pages'],
    ['/scrap', '?url=http%3A%2F%2Fa.onion%2F%3Fx%3D1%26y%3D2', '/pages?url=http%3A%2F%2Fa.onion%2F%3Fx%3D1%26y%3D2'],
    ['/scrap-detail/5/http%3A%2F%2Fa.onion%2Fx', '', '/pages/5/http%3A%2F%2Fa.onion%2Fx'],
    ['/investigator', '', '/chat'], ['/investigator', '?tab=watches', '/watches'], ['/investigator', '?chat=5', '/chat/5'],
    ['/investigator', '?chat=x', '/chat'], ['/investigator', '?ask=About+page+5%3A+', '/chat?ask=About+page+5%3A+'],
    ['/crawler', '', '/admin/crawler'], ['/crawler', '?status=paused&q=a.test', '/admin/crawler?status=paused&q=a.test'], ['/agents', '', '/admin/agents'],
    ['/admin', '', '/admin/users'], ['/admin/', '', '/admin/users'], ['/admin/requests', '', '/admin/crawler/requests'], ['/admin/cases', '', '/admin/holds'],
  ]
  for (const [path, search, to] of moved) {
    expect(movedTo(path, search), path + search).toBe(to)
    expect(movedTo(...(to.split(/(?=\?)/) as [string, string])), to).toBeNull() // so it ends there
  }
})

it('leaves the other addresses alone', () => {
  for (const path of ['/pages', '/pages/5/http%3A%2F%2Fa.onion', '/cases/3', '/chat/5', '/admin/users', '/admin/nothing', '/profile', '/docs/admin/users', '/setup', '/nothing']) {
    expect(movedTo(path), path).toBeNull()
  }
})

it('names the pages, without anything of their content', () => {
  expect(['/pages', '/pages/12/http%3A%2F%2Fsecret.onion', '/cases/3', '/admin/holds', '/admin/crawler/requests', '/admin/x', '/nothing', '/constructor'].map(titleOf))
    .toEqual(['Saved pages', 'Page 12', 'Case 3', 'Cases on hold', 'Crawler', 'Administration', 'Page not found', 'Page not found'])
})

it('finds the guide and the number', () => {
  expect(['/pages', '/pages/1/x', '/watches', '/admin/pages', '/profile', '/admin/x'].map(guideOf))
    .toEqual(['/docs/using/scraping', '/docs/using/results', '/docs/using/cases', '/docs/admin/hidden-pages', '/docs', '/docs'])
  expect([numberIn('/chat/5', 'chat'), numberIn('/chat', 'chat'), numberIn('/chat/5x', 'chat'), numberIn('/cases/5', 'chat')]).toEqual([5, null, null, null])
})
