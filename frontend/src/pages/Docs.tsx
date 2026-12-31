import { useEffect, useRef, useState } from 'react'
import AppLink from '../components/AppLink'
import Markdown from '../components/Markdown'
import ErrorPage from './ErrorPage'

// The texts are docs/**/*.md, so they can also be read on GitHub before the app is installed
const FILES = import.meta.glob('../../docs/**/*.md', { query: '?raw', import: 'default', eager: true }) as Record<string, string>
const GROUPS: [string, string[]][] = [
  ['Getting started', ['README', 'getting-started/install-windows', 'getting-started/install-docker', 'getting-started/install-other', 'getting-started/first-run']],
  ['Using it', ['using/scraping', 'using/results', 'using/chat', 'using/cases', 'using/alerts']],
  ['For administrators', ['admin/users', 'admin/hidden-pages', 'admin/crawler', 'admin/agents', 'admin/settings', 'admin/maintenance']],
  ['Help', ['help/troubleshooting', 'help/safety']],
]
const ORDER = GROUPS.flatMap(([, pages]) => pages)

const textOf = (page: string) => FILES[`../../docs/${page}.md`]
const titleOf = (page: string) => /^# (.+)/.exec(textOf(page))?.[1].trim() ?? page
const addressOf = (page: string) => (page === 'README' ? '/docs' : `/docs/${page}`)
const current = () => window.location.pathname.replace(/^\/docs\/?|\/$/g, '') || 'README'

export default function Docs() {
  const [page, setPage] = useState(current)
  const top = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const follow = () => setPage(current())
    window.addEventListener('popstate', follow)
    return () => window.removeEventListener('popstate', follow)
  }, [])
  useEffect(() => {
    top.current?.scrollIntoView() // no return: Chrome gives a promise, React expects a function
  }, [page])

  const at = ORDER.indexOf(page)
  if (at < 0) return <ErrorPage error={404} />

  const resolve = (href: string) => {
    const file = new URL(href, `http://x/${page}`).pathname.slice(1).replace(/\.md$/, '')
    return addressOf(file)
  }
  const menu = GROUPS.map(([name, pages]) => (
    <div key={name} className="space-y-1">
      <p className="px-3 pt-3 text-xs font-semibold uppercase text-muted-foreground">{name}</p>
      {pages.map(p => (
        <AppLink key={p} href={addressOf(p)} aria-current={p === page ? 'page' : undefined}
          className={`block rounded-md px-3 py-1.5 text-sm ${p === page ? 'bg-neutral-200 font-medium dark:bg-neutral-800' : 'hover:bg-neutral-100 dark:hover:bg-neutral-900'}`}>
          {titleOf(p)}
        </AppLink>
      ))}
    </div>
  ))
  return (
    <div ref={top} className="flex flex-col gap-8 md:flex-row">
      <nav aria-label="Documentation" className="hidden w-60 shrink-0 md:block">{menu}</nav>
      {/* The key closes the menu after a choice */}
      <details key={page} className="rounded-md border p-3 md:hidden">
        <summary className="cursor-pointer text-sm font-medium">All pages</summary>
        <nav aria-label="Documentation">{menu}</nav>
      </details>
      <div className="min-w-0 max-w-3xl flex-1">
        <Markdown text={textOf(page)} resolve={resolve} />
        <div className="mt-10 flex justify-between gap-4 text-sm">
          {at > 0 ? <AppLink className="underline" href={addressOf(ORDER[at - 1])}>← {titleOf(ORDER[at - 1])}</AppLink> : <span />}
          {at < ORDER.length - 1 && <AppLink className="text-right underline" href={addressOf(ORDER[at + 1])}>{titleOf(ORDER[at + 1])} →</AppLink>}
        </div>
      </div>
    </div>
  )
}
