import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import api from '../services/api'
import AppLink from './AppLink'
import { Button } from './ui/button'
import { Input } from './ui/input'

type Limits = { max_depth: number; max_pages: number; delay_seconds: number; recrawl_hours: number }
type LinkedSite = { id: number; host: string; status: string; title: string | null }
type Details = Limits & {
  start_url: string
  status: string
  category: string | null
  notes: string | null
  respect_robots: boolean
  all_languages: boolean
  robots_txt: string
  pages: {
    url: string
    depth: number
    status: string
    last_error: string | null
    session_id: number | null
    final_url: string | null
    title: string | null
    versions: number
  }[]
  /** How many are left out of `pages`, because they were hidden or deleted */
  removed_pages: number
  /** Users who may read its crawled pages, because their request was approved */
  readers: { id: number; username: string }[]
  links_to: LinkedSite[]
  linked_by: LinkedSite[]
}

const LIMITS: { name: keyof Limits; label: string; min: number; max: number }[] = [
  { name: 'max_depth', label: 'Link depth', min: 0, max: 10 },
  { name: 'max_pages', label: 'Pages at most', min: 1, max: 10000 },
  { name: 'delay_seconds', label: 'Seconds between requests', min: 5, max: 3600 },
  { name: 'recrawl_hours', label: 'Visit again after hours (0: never)', min: 0, max: 8760 },
]

const EDITABLE = ['max_depth', 'max_pages', 'delay_seconds', 'recrawl_hours', 'respect_robots', 'all_languages', 'category', 'notes'] as const

/** The server's new state, with every field that was changed here since `base` kept */
function keepEdits(fresh: Details, now: Details, base: Details): Details {
  const edits = EDITABLE.filter(name => now[name] !== base[name]).map(name => [name, now[name]])
  return { ...fresh, ...Object.fromEntries(edits) }
}

/** Limits, notes, pages and links of one site in the directory */
export default function CrawlerSite({ id, onChanged }: { id: number; onChanged: () => void }) {
  const [site, setSite] = useState<Details | null>(null)
  const [saved, setSaved] = useState<Details | null>(null) // without the edits in the form
  const [message, setMessage] = useState('')
  const status = useRef<HTMLSpanElement>(null)

  useEffect(() => {
    api
      .get(`/api/admin/crawler/sites/${id}`)
      .then(r => {
        setSite(r.data)
        setSaved(r.data)
      })
      .catch((e: Error) => setMessage(e.message))
  }, [id])

  if (!site || !saved) return <p className="mt-3 text-muted-foreground">{message || 'Loading…'}</p>

  /** base: what the server knows once `change` is done, apart from its own changes */
  const run = async (change: () => Promise<{ data: Details }>, base: Details, done: string) => {
    try {
      const fresh = (await change()).data
      setSite(now => now && keepEdits(fresh, now, base))
      setSaved(fresh)
      setMessage(done)
      onChanged()
    } catch (e) {
      setMessage((e as Error).message)
    }
  }
  const save = (e: FormEvent) => {
    e.preventDefault()
    const { max_depth, max_pages, delay_seconds, recrawl_hours, respect_robots, all_languages, category, notes } = site
    run(
      () => api.put(`/api/admin/crawler/sites/${id}`, {
        max_depth, max_pages, delay_seconds, recrawl_hours, respect_robots, all_languages, category: category || null, notes: notes || null,
      }),
      site,
      'Saved'
    )
  }

  const removeReader = async (reader: number, name: string) => {
    if (!window.confirm(`${name} can then not read the crawled pages of this site any more, also not in the chat. The crawl goes on. Continue?`)) return
    await run(() => api.del(`/api/admin/crawler/sites/${id}/readers/${reader}`), saved, `${name} cannot read its pages any more`)
    status.current?.focus() // the button is gone
  }

  return (
    <div className="mt-3 rounded-md border p-4 space-y-4">
      <form onSubmit={save} className="space-y-3">
        <div className="grid gap-3 sm:grid-cols-4">
          {LIMITS.map(({ name, label, min, max }) => (
            <label key={name} className="block">
              <span className="block mb-1 text-xs text-muted-foreground">{label}</span>
              <Input
                type="number" required min={min} max={max} value={site[name]}
                onChange={e => setSite({ ...site, [name]: Number(e.target.value) })}
              />
            </label>
          ))}
        </div>
        <label className="block">
          <span className="block mb-1 text-xs text-muted-foreground">Category</span>
          <Input maxLength={50} value={site.category ?? ''} onChange={e => setSite({ ...site, category: e.target.value })} />
        </label>
        <label className="block">
          <span className="block mb-1 text-xs text-muted-foreground">Notes</span>
          <textarea
            className="w-full rounded-md border border-input bg-background px-3 py-2" rows={3} maxLength={10000}
            value={site.notes ?? ''} onChange={e => setSite({ ...site, notes: e.target.value })}
          />
        </label>
        <label className="flex items-center gap-2">
          <input
            type="checkbox" checked={site.respect_robots}
            onChange={e => setSite({ ...site, respect_robots: e.target.checked })}
          />
          Follow robots.txt
        </label>
        <label className="flex items-center gap-2">
          <input
            type="checkbox" checked={site.all_languages ?? false}
            onChange={e => setSite({ ...site, all_languages: e.target.checked })}
          />
          Visit every language of a page (otherwise only the first)
        </label>
        <div className="flex flex-wrap items-center gap-3">
          <Button size="sm" type="submit">Save</Button>
          {site.status === 'approved' && (
            <Button
              size="sm" type="button" variant="secondary"
              onClick={() => run(() => api.post(`/api/admin/crawler/sites/${id}/crawl-again`), saved, 'All its pages are waiting for a new visit')}
            >
              Crawl again
            </Button>
          )}
          <span ref={status} role="status" tabIndex={-1} className="outline-none">{message}</span>
        </div>
      </form>

      <div>
        <h3 className="font-medium mb-1">Pages {site.pages.length === 200 && '(first 200)'}</h3>
        {site.pages.length === 0 && site.removed_pages === 0 && <p className="italic text-muted-foreground">None yet.</p>}
        <ul className="max-h-72 overflow-y-auto space-y-1">
          {site.pages.map(page => (
            <li key={page.url} className="break-all">
              <span className="text-xs text-muted-foreground">{page.status} · </span>
              {page.session_id && page.final_url ? (
                <AppLink className="hover:underline" href={`/pages/${page.session_id}/${encodeURIComponent(page.final_url)}`}>
                  {page.title || page.url}
                </AppLink>
              ) : page.url}
              {page.title && <span className="text-xs text-muted-foreground"> · {pathOf(page.url)}</span>}
              {page.versions > 1 && <span className="text-xs"> · {page.versions} versions</span>}
              {page.last_error && <span className="text-xs text-danger"> · {page.last_error}</span>}
            </li>
          ))}
        </ul>
        {site.removed_pages > 0 && (
          <p className="text-xs text-muted-foreground">Not listed: {site.removed_pages} hidden or deleted {site.removed_pages === 1 ? 'page' : 'pages'}</p>
        )}
      </div>

      {site.readers.length > 0 && (
        <div>
          <h3 className="mb-1 font-medium">Who can read its crawled pages</h3>
          <p className="text-xs text-muted-foreground">They asked for the crawl in the chat. The administrator who approved the site first can read them anyway.</p>
          <ul className="mt-2 space-y-1">
            {site.readers.map(({ id: reader, username }) => (
              <li key={reader} className="flex flex-wrap items-center gap-3">
                {username}
                <Button size="sm" type="button" variant="outline" onClick={() => removeReader(reader, username)}>Take access away<span className="sr-only">: {username}</span></Button>
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="grid gap-4 sm:grid-cols-2">
        <Links title="Links to" sites={site.links_to} />
        <Links title="Linked by" sites={site.linked_by} />
      </div>
      {site.robots_txt && (
        <details>
          <summary className="cursor-pointer">robots.txt</summary>
          <pre className="mt-2 text-xs whitespace-pre-wrap break-all">{site.robots_txt}</pre>
        </details>
      )}
    </div>
  )
}

const pathOf = (url: string) => url.replace(/^\w+:\/\/[^/]+/, '')

function Links({ title, sites }: { title: string; sites: LinkedSite[] }) {
  return (
    <div>
      <h3 className="font-medium mb-1">{title}</h3>
      {sites.length === 0 && <p className="italic text-muted-foreground">None known.</p>}
      <ul className="max-h-40 overflow-y-auto space-y-1">
        {sites.map(site => (
          <li key={site.id} className="break-all">
            <AppLink className="underline" href={`/admin/crawler?site=${encodeURIComponent(site.host)}`}>{site.title || site.host}</AppLink> <span className="text-xs text-muted-foreground">({site.status}) {site.title && site.host}</span>
          </li>
        ))}
      </ul>
    </div>
  )
}
