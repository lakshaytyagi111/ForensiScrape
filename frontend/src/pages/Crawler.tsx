import { useCallback, useState } from 'react'
import type { FormEvent, ReactNode } from 'react'
import { Play, Square } from 'lucide-react'
import { useLoad } from '../hooks/useLoad'
import api, { ApiError } from '../services/api'
import { Card, CardContent } from '../components/ui/card'
import { Button } from '../components/ui/button'
import { Input } from '../components/ui/input'
import ErrorPage from './ErrorPage'
import CrawlerSite from '../components/CrawlerSite'
import LoadFailed from '../components/LoadFailed'

type State = 'running' | 'idle' | 'stopped' | 'outside_hours' | 'daily_limit'
type Settings = {
  enabled: boolean
  active_from: number | null
  active_to: number | null
  max_requests_per_day: number
  requests_today: number
  stop_terms: string
  server_time: string
}
type Overview = {
  state: State
  settings: Settings
  sites: Record<Status, number>
  active: string[]
  next_request_at: number | null
  tor_connected: boolean
  blocklist: { entries: number; updated_at: number | null; updating: boolean; problem: string | null }
  log: { at: number; who: string; action: string }[]
}
type Status = 'discovered' | 'approved' | 'paused' | 'blocked'
type Site = {
  id: number
  host: string
  status: Status
  status_reason: string | null
  title: string | null
  link_text: string | null
  category: string | null
  priority: string | null
  linked_from: number
  last_error: string | null
  pages_done: number
  pages_queued: number
}

type Added = { added: number; errors: { url: string; error: string }[] }

const STATES: Record<State, { label: string; color: string }> = {
  running: { label: 'Running', color: 'bg-green-500' },
  idle: { label: 'On, nothing to do', color: 'bg-blue-500' },
  stopped: { label: 'Stopped', color: 'bg-neutral-400' },
  outside_hours: { label: 'On, waiting for its hours', color: 'bg-yellow-500' },
  daily_limit: { label: 'On, daily limit reached', color: 'bg-yellow-500' },
}
const TABS: Status[] = ['discovered', 'approved', 'paused', 'blocked']
const getOverview = async (): Promise<Overview> => (await api.get('/api/admin/crawler')).data
const field = 'w-full rounded-md border border-input bg-background px-3 py-2 text-sm'
const time = (seconds: number) => new Date(seconds * 1000).toLocaleString()

export default function Crawler() {
  const { data: overview, error: failure, reload: reloadOverview } = useLoad(getOverview, 4000)
  const [error, setError] = useState<string | null>(null)
  const [tab, setTab] = useState<Status>('approved')
  const [search, setSearch] = useState('')
  const [offset, setOffset] = useState(0)
  const [selected, setSelected] = useState<number[]>([])
  const [open, setOpen] = useState<number | null>(null)

  const getList = useCallback(
    async (): Promise<{ sites: Site[]; more: boolean }> =>
      (await api.get(`/api/admin/crawler/sites?status=${tab}&offset=${offset}&q=${encodeURIComponent(search)}`)).data,
    [tab, offset, search])
  const { data: list, error: listFailure, reload: reloadList } = useLoad(getList, 4000)
  const load = () => Promise.all([reloadOverview(), reloadList()])
  // A site can leave the list while it is selected. Never act on one that is not visible
  const chosen = list ? selected.filter(id => list.sites.some(site => site.id === id)) : []

  /** Other rows: nothing of the old ones may stay selected or open */
  const show = (status: Status, start = 0, text = search) => {
    setTab(status)
    setOffset(start)
    setSearch(text)
    setSelected([])
    setOpen(null)
    setError(null)
  }

  /** Runs a change and reloads. Returns its result, or null after an error. */
  const act = async <T,>(change: () => Promise<T>): Promise<T | null> => {
    try {
      const result = await change()
      setError(null)
      await load()
      return result
    } catch (e) {
      setError((e as Error).message)
      return null
    }
  }
  const saveSettings = (changes: Partial<Settings>) => act(() => api.put('/api/admin/crawler', changes))
  const setStatus = async (status: Status) => {
    if (await act(() => api.put('/api/admin/crawler/sites', { ids: chosen, status }))) setSelected([])
  }

  /** With nothing added the answer is a 400, which still lists the reasons */
  const addSites = (data: object) => act(async (): Promise<Added> => {
    try {
      return (await api.post('/api/admin/crawler/sites', data)).data
    } catch (e) {
      const refused = e instanceof ApiError && e.status === 400 ? (e.data?.data as Added | undefined) : undefined
      if (refused) return refused
      throw e
    }
  })

  // Once the page is filled, a short outage only shows a message on it. A lost role or session ends it
  const status = failure instanceof ApiError ? failure.status : null
  if (failure && (!overview || status === 401 || status === 403)) return <ErrorPage error={failure} retrying={status !== 401 && status !== 403} />
  if (!overview) return <p className="text-sm text-muted-foreground">Loading…</p>

  const { settings } = overview
  const state = STATES[overview.state]
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold">Crawler</h1>
        <p className="text-sm text-muted-foreground mt-1">
          Visits only approved sites, one request at a time per site, through Tor. New onion sites it finds wait here for review.
        </p>
      </div>
      {error && <p role="alert" className="text-sm text-danger">{error}</p>}
      {failure !== null && <LoadFailed what="the current state" error={failure} onRetry={reloadOverview} />}

      <Card>
        <CardContent className="p-5 flex flex-wrap items-center gap-x-6 gap-y-2 text-sm">
          <span className="font-medium">Abuse sites</span>
          <span>
            {overview.blocklist.updated_at
              ? `${overview.blocklist.entries.toLocaleString()} onion sites are never opened. List of ${time(overview.blocklist.updated_at)}`
              : 'No list loaded yet. Load it before you scrape or crawl onion sites'}
          </span>
          {overview.blocklist.problem && <span className="text-danger">{overview.blocklist.problem}</span>}
          <Button size="sm" variant="secondary" className="ml-auto" disabled={overview.blocklist.updating} onClick={() => act(() => api.post('/api/admin/crawler/blocklist'))}>
            {overview.blocklist.updating ? 'Loading…' : 'Load the list from Ahmia'}
          </Button>
        </CardContent>
      </Card>
      <Card>
        <CardContent className="p-5 flex flex-wrap items-center gap-x-8 gap-y-3 text-sm">
          <div className="flex items-center gap-2 font-medium">
            <span className={`h-2.5 w-2.5 rounded-full ${state.color}`} />
            <span data-testid="state">{state.label}</span>
          </div>
          <span>{settings.requests_today} of {settings.max_requests_per_day} requests today</span>
          {settings.enabled && !overview.tor_connected && <span>Tor not checked yet, or down</span>}
          {overview.active.length > 0
            ? <span className="break-all">Now: {overview.active.join(', ')}</span>
            : settings.enabled && overview.next_request_at && <span>Next request: {time(overview.next_request_at)}</span>}
          <Button
            className="ml-auto"
            variant={settings.enabled ? 'destructive' : 'default'}
            onClick={() => saveSettings({ enabled: !settings.enabled })}
          >
            {settings.enabled ? <><Square /> Stop</> : <><Play /> Start</>}
          </Button>
        </CardContent>
      </Card>

      <div className="grid gap-6 lg:grid-cols-2">
        <AddSites onAdd={addSites} />
        <SettingsForm settings={settings} onSave={saveSettings} />
      </div>

      <Card>
        <CardContent className="p-5 space-y-4">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-lg font-semibold mr-2">Site directory</h2>
            {TABS.map(status => (
              <Button key={status} size="sm" variant={tab === status ? 'default' : 'secondary'} onClick={() => show(status)}>
                {status} ({overview.sites[status]})
              </Button>
            ))}
            <Input
              className="w-56 sm:ml-auto"
              placeholder="Search name, title, notes"
              aria-label="Search sites"
              value={search}
              onChange={e => show(tab, 0, e.target.value)}
            />
          </div>

          {chosen.length > 0 && (
            <div className="flex items-center gap-2 text-sm">
              {chosen.length} selected:
              {tab !== 'approved' && <Button size="sm" onClick={() => setStatus('approved')}>Approve</Button>}
              {tab === 'approved' && <Button size="sm" variant="secondary" onClick={() => setStatus('paused')}>Pause</Button>}
              {tab !== 'blocked' && <Button size="sm" variant="destructive" onClick={() => setStatus('blocked')}>Block</Button>}
            </div>
          )}

          {listFailure !== null && <LoadFailed what="the sites" error={listFailure} onRetry={reloadList} />}
          {!list && listFailure === null && <p className="text-sm text-muted-foreground">Loading…</p>}
          {list?.sites.length === 0 && <p className="text-sm italic text-muted-foreground">No sites here.</p>}
          <ul className="divide-y">
            {list?.sites.map(site => (
              <li key={site.id} className="py-3 text-sm">
                <div className="flex items-start gap-3">
                  <input
                    type="checkbox"
                    className="mt-1"
                    aria-label={`Select ${site.host}`}
                    checked={selected.includes(site.id)}
                    onChange={e => setSelected(old => (e.target.checked ? [...old, site.id] : old.filter(id => id !== site.id)))}
                  />
                  <button className="min-w-0 flex-1 text-left" onClick={() => setOpen(open === site.id ? null : site.id)}>
                    <span className="block font-medium break-all">{site.title || site.link_text || site.host}</span>
                    <span className="block text-xs text-muted-foreground break-all">{site.host}</span>
                    {(site.status_reason || site.last_error) && (
                      <span className="block text-xs text-danger">{site.status_reason || site.last_error}</span>
                    )}
                  </button>
                  <div className="shrink-0 text-right text-xs text-muted-foreground">
                    {site.category && <div className="font-medium">{site.category}{site.priority && `, ${site.priority}`}</div>}
                    <div>{site.pages_done} pages, {site.pages_queued} waiting</div>
                    <div>linked from {site.linked_from} site(s)</div>
                  </div>
                </div>
                {open === site.id && <CrawlerSite id={site.id} onChanged={load} />}
              </li>
            ))}
          </ul>
          <div className="flex gap-2">
            {offset > 0 && <Button size="sm" variant="secondary" onClick={() => show(tab, offset - 50)}>Previous</Button>}
            {list?.more && <Button size="sm" variant="secondary" onClick={() => show(tab, offset + 50)}>Next</Button>}
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardContent className="p-5 space-y-1 text-sm">
          <h2 className="text-lg font-semibold mb-2">Activity</h2>
          {overview.log.length === 0 && <p className="italic text-muted-foreground">Nothing yet.</p>}
          {overview.log.map((entry, i) => (
            <p key={i} className="break-all">
              <span className="text-muted-foreground">{time(entry.at)} · {entry.who} ·</span> {entry.action}
            </p>
          ))}
        </CardContent>
      </Card>
    </div>
  )
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="block text-sm">
      <span className="block mb-1 text-muted-foreground">{label}</span>
      {children}
    </label>
  )
}

function AddSites({ onAdd }: { onAdd: (data: object) => Promise<Added | null> }) {
  const [urls, setUrls] = useState('')
  const [category, setCategory] = useState('')
  const [result, setResult] = useState<string[]>([])

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    const list = urls.split(/\s+/).filter(Boolean)
    if (!list.length) return
    const response = await onAdd({ urls: list, ...(category ? { category } : {}) })
    if (!response) return
    setResult([`${response.added} added`, ...response.errors.map(x => `${x.url}: ${x.error}`)])
    setUrls(response.errors.map(x => x.url).join('\n'))
  }

  return (
    <Card>
      <CardContent className="p-5">
        <form onSubmit={submit} className="space-y-3">
          <h2 className="text-lg font-semibold">Add sites</h2>
          <Field label="Addresses, one per line. They are approved at once.">
            <textarea className={field} rows={5} value={urls} onChange={e => setUrls(e.target.value)} />
          </Field>
          <Field label="Category (optional), for example forum or market">
            <Input maxLength={50} value={category} onChange={e => setCategory(e.target.value)} />
          </Field>
          <Button type="submit">Add and approve</Button>
          <div role="status">{result.map((line, i) => <p key={i} className="text-sm break-all">{line}</p>)}</div>
        </form>
      </CardContent>
    </Card>
  )
}

function SettingsForm({ settings, onSave }: { settings: Settings; onSave: (s: Partial<Settings>) => Promise<unknown> }) {
  // Kept apart from the live values, which reload every few seconds
  const [draft, setDraft] = useState({
    from: settings.active_from?.toString() ?? '',
    to: settings.active_to?.toString() ?? '',
    limit: String(settings.max_requests_per_day),
    terms: settings.stop_terms,
  })
  const [saved, setSaved] = useState(false)
  const change = (part: Partial<typeof draft>) => {
    setDraft({ ...draft, ...part })
    setSaved(false)
  }
  const hour = (value: string) => (value === '' ? null : Number(value))
  const hours = (
    <>
      <option value="">any time</option>
      {Array.from({ length: 24 }, (_, h) => <option key={h} value={h}>{String(h).padStart(2, '0')}:00</option>)}
    </>
  )

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setSaved(Boolean(await onSave({
      active_from: hour(draft.from),
      active_to: hour(draft.to),
      max_requests_per_day: Number(draft.limit),
      stop_terms: draft.terms,
    })))
  }

  return (
    <Card>
      <CardContent className="p-5">
        <form onSubmit={submit} className="space-y-3">
          <h2 className="text-lg font-semibold">When to run</h2>
          <div className="grid gap-3 sm:grid-cols-3">
            <Field label="From">
              <select className={field} value={draft.from} onChange={e => change({ from: e.target.value })}>{hours}</select>
            </Field>
            <Field label="Until">
              <select className={field} value={draft.to} onChange={e => change({ to: e.target.value })}>{hours}</select>
            </Field>
            <Field label="Requests per day">
              <Input type="number" min={1} max={100000} required value={draft.limit} onChange={e => change({ limit: e.target.value })} />
            </Field>
          </div>
          <p className="text-xs text-muted-foreground">Server time is now {settings.server_time}.</p>
          <Field label="Stop terms, one per line. A site with one in a title or heading is blocked, and the page is not saved.">
            <textarea className={field} rows={3} value={draft.terms} onChange={e => change({ terms: e.target.value })} />
          </Field>
          <Button type="submit" variant="secondary">Save</Button>
          {saved && <span className="ml-3 text-sm">Saved</span>}
        </form>
      </CardContent>
    </Card>
  )
}
