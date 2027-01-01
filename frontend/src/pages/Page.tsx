import { useCallback, useState, type ReactNode } from 'react'
import AddressWarning from '../components/AddressWarning'
import AppLink from '../components/AppLink'
import CopyButton from '../components/CopyButton'
import LongList from '../components/LongList'
import PageContent from '../components/PageContent'
import Provenance, { type Capture } from '../components/Provenance'
import RelatedSites from '../components/RelatedSites'
import ReportPage, { PageHidden, type Reported } from '../components/ReportPage'
import SaveToCase from '../components/SaveToCase'
import { Button } from '../components/ui/button'
import { Card, CardContent } from '../components/ui/card'
import WatchButton from '../components/WatchButton'
import { useLoad } from '../hooks/useLoad'
import api, { ApiError } from '../services/api'
import { CONTACTS } from '../services/contacts'
import { timeText } from '../services/time'
import type { ContentSummary } from '../services/types'
import { cleanTitle, hostOf } from '../services/utils'
import ErrorPage from './ErrorPage'

/** GET /scrap/my-scraps/<id>/<url> */
type SavedPage = {
  session_data: {
    id: number
    original_url: string | null
    final_url: string
    scraped_at: string
    content_summary: ContentSummary | null
    // Only pages saved while the Gemini analysis was in use have one
    gemini_analysis: { summary?: string } | null
  }
  images: { alt_text: string | null; image_url: string }[]
  urls: Link[]
  emails: { email: string; email_type: 'regular' | 'maybe' }[]
  crypto_addresses: { address: string; crypto_type: string }[]
  redirects: { redirect_url: string }[]
  /** Everything else that the rules found */
  contacts: { kind: string; value: string }[]
  capture: Capture | null
  has_source: boolean
  /** Is it among the own pages? If not, a colleague or the crawler saved it. Only then it can be put into a case */
  mine: boolean
  /** The own cases that use it */
  cases: { id: number; title: string }[]
}
type Link = { url: string; url_text: string | null; in_menu: boolean }

/** /pages/<number>/<encoded address> */
function addressOf(path: string) {
  const [, , id, ...rest] = path.split('/')
  if (!/^\d+$/.test(id) || !rest.length) return null
  try {
    return { id, url: decodeURIComponent(rest.join('/')) }
  } catch {
    return null
  }
}

/** One saved page: what it says, what was found on it, and the proof. Everything from the page is plain text, never a link */
export default function Page({ path }: { path: string }) {
  const [address] = useState(() => addressOf(path))
  return address?.url ? <Loaded {...address} /> : <ErrorPage error={404} />
}

function Loaded({ id, url }: { id: string; url: string }) {
  const load = useCallback(async (): Promise<SavedPage> => (await api.get(`/api/scrap/my-scraps/${id}/${encodeURIComponent(url)}`)).data, [id, url])
  const { data, error, reload } = useLoad(load)
  const [hidden, setHidden] = useState<Reported | null>(null)
  const [added, setAdded] = useState(false)

  if (hidden) return <PageHidden how={hidden} />
  if (error instanceof ApiError && error.status === 404) return <ErrorPage error={404} text="It does not exist, or it was removed." />
  if (error !== null && !data) return <ErrorPage error={error} />
  if (!data) return <p className="text-sm text-muted-foreground">Loading the page…</p>

  const { session_data: page, capture, cases, urls, images } = data
  const host = hostOf(page.final_url)
  const menu = urls.filter(link => link.in_menu)
  const forwarded = page.original_url && page.original_url !== page.final_url
  return (
    <div className="space-y-6">
      <div className="space-y-2 text-sm">
        <h1 className="text-2xl font-semibold [overflow-wrap:anywhere]">{cleanTitle(page.content_summary?.title) || 'Page without a title'}</h1>
        <p className="text-muted-foreground">Page {page.id} · <AppLink className="break-all underline" title="Your pages of this site" href={`/pages?site=${encodeURIComponent(host.replace(/:\d+$/, ''))}`}>{host}</AppLink></p>
        <div className="flex flex-wrap items-center gap-3">
          <span className="min-w-0 break-all">{page.final_url}</span>
          <CopyButton value={page.final_url} label="Copy address" />
        </div>
        {forwarded && (
          <div>
            <p className="break-all">Asked for {page.original_url}</p>
            {data.redirects.length > 0 && (
              <details>
                <summary className="cursor-pointer">The site forwarded {data.redirects.length === 1 ? 'once' : `${data.redirects.length} times`}</summary>
                <ol className="mt-1 list-decimal space-y-1 pl-5">{data.redirects.map((r, i) => <li key={i} className="break-all">{r.redirect_url}</li>)}</ol>
              </details>
            )}
          </div>
        )}
        <p>{capture ? 'Fetched' : 'Saved'} {timeText(capture?.fetched_at ?? page.scraped_at)}</p>
        {cases.length > 0 && (
          <p>In your cases: {cases.map((c, i) => <span key={c.id}>{i > 0 && ', '}<AppLink className="underline [overflow-wrap:anywhere]" href={`/cases/${c.id}`}>{c.title}</AppLink></span>)}</p>
        )}
      </div>

      {!data.mine && <AddPage id={page.id} url={page.final_url} onAdded={async () => { setAdded(true); await reload() }} />}
      {added && data.mine && <p role="status" className="text-sm">Added. The site was not opened. You can now put it into a case, ask about it and find it in your list.</p>}
      <div className="flex flex-wrap items-center gap-3">
        {data.mine && <SaveToCase item={{ session_id: page.id }} onSaved={reload} />}
        {data.mine && <Button size="sm" variant="outline" asChild><AppLink href={`/chat?ask=${encodeURIComponent(`About page ${page.id}: `)}`}>Ask in the chat</AppLink></Button>}
        <Button size="sm" variant="outline" asChild><AppLink href={`/pages?url=${encodeURIComponent(page.final_url)}&again=1`}>Fetch again…</AppLink></Button>
        <WatchButton kind="site" value={page.final_url} label="Watch this site" />
        <ReportPage id={page.id} url={page.final_url} onHidden={setHidden} />
      </div>

      <Found data={data} />
      <PageContent id={page.id} url={page.final_url} hasSource={data.has_source} />

      <Section title={`Links (${urls.length.toLocaleString()})`}>
        {urls.length === 0 ? <None>No links were found.</None> : (
          <>
            <AddressWarning />
            <Links links={urls.filter(link => !link.in_menu)} />
          </>
        )}
        {menu.length > 0 && (
          <details>
            <summary className="cursor-pointer text-sm text-muted-foreground">{menu.length} menu links that most pages of this site have</summary>
            <div className="mt-3 space-y-3"><Links links={menu} /></div>
          </details>
        )}
      </Section>

      <RelatedSites sessionId={id} finalUrl={url} captured={capture !== null} />

      <Section title={`Pictures (${images.length.toLocaleString()})`}>
        <p className="text-sm text-muted-foreground">Pictures are never downloaded. Only their address and description are saved.</p>
        <LongList items={images} textOf={image => `${image.alt_text ?? ''} ${image.image_url}`}>
          {shown => shown.map((image, i) => <Entry key={i} label={cleanTitle(image.alt_text)} value={image.image_url}><CopyButton value={image.image_url} label="Copy address" /></Entry>)}
        </LongList>
      </Section>

      <Provenance capture={capture} file={data.has_source ? { id: page.id, url: page.final_url } : null} />

      {page.gemini_analysis?.summary && (
        <Section title="Old summary by a language model">
          <p className="text-sm text-muted-foreground">A lead, not a finding. It was not checked.</p>
          <p className="text-sm">{page.gemini_analysis.summary}</p>
        </Section>
      )}
    </div>
  )
}

/** Cases and the chat use only the own pages. Never say whose page it is: nobody else should learn that */
function AddPage({ id, url, onAdded }: { id: number; url: string; onAdded: () => Promise<void> }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const add = async () => {
    if (busy) return
    setBusy(true)
    setError(null)
    try {
      await api.post(`/api/scrap/add/${id}/${encodeURIComponent(url)}`)
      await onAdded()
    } catch (e) {
      setError((e as Error).message)
    }
    setBusy(false)
  }
  return (
    <div className="flex flex-wrap items-center gap-3 rounded-md border p-4 text-sm">
      <p>This page is not among your saved pages: another user or the crawler saved it. Add it to put it into a case or ask about it. The site is not opened.</p>
      <Button size="sm" aria-disabled={busy} onClick={add}>{busy ? 'Adding…' : 'Add to my saved pages'}</Button>
      {error && <p role="alert" className="basis-full text-danger">{error}</p>}
    </div>
  )
}

const NOT_WATCHED = ['leak', 'software']

function Found({ data }: { data: SavedPage }) {
  const mails = (kind: string) => data.emails.filter(e => e.email_type === kind).map(e => ({ value: e.email }))
  const groups: { key: string; title: string; entries: { value: string; label?: string }[] }[] = [
    { key: 'crypto', title: 'Wallets', entries: data.crypto_addresses.map(c => ({ value: c.address, label: c.crypto_type })) },
    { key: 'email', title: 'E-mail addresses', entries: mails('regular') },
    { key: 'maybe', title: 'Possible e-mail addresses, rebuilt from disguised text. Check them on the page', entries: mails('maybe') },
    ...CONTACTS.map(([key, title]) => ({ key, title, entries: data.contacts.filter(c => c.kind === key) })),
  ]
  const found = groups.filter(group => group.entries.length > 0)
  return (
    <Section title="Found on this page">
      {found.length === 0 ? <None>No wallets or contacts were found.</None> : (
        <p className="text-sm text-muted-foreground">Found by rules. They show that something is on the page, not whom it belongs to.</p>
      )}
      {found.map(({ key, title, entries }) => (
        <div key={key} className="space-y-2">
          <h3 className="font-medium">{title} ({entries.length.toLocaleString()})</h3>
          <LongList items={entries} textOf={entry => `${entry.label ?? ''} ${entry.value}`}>
            {shown => shown.map((entry, i) => (
              <Entry key={i} label={entry.label} value={entry.value}>
                <CopyButton value={entry.value} />
                <Button size="sm" variant="outline" asChild><AppLink href={`/pages?q=${encodeURIComponent(entry.value.slice(0, 200))}`}>Find in your pages</AppLink></Button>
                {!NOT_WATCHED.includes(key) && <WatchButton kind="value" value={entry.value} />}
              </Entry>
            ))}
          </LongList>
        </div>
      ))}
    </Section>
  )
}

function Links({ links }: { links: Link[] }) {
  if (links.length === 0) return <None>No links only on this page.</None>
  return (
    <LongList items={links} textOf={link => `${link.url_text ?? ''} ${link.url}`}>
      {shown => shown.map((link, i) => (
        <Entry key={i} label={cleanTitle(link.url_text)} value={link.url}>
          <CopyButton value={link.url} label="Copy address" />
          {/^https?:/.test(link.url) && <Button size="sm" variant="outline" asChild><AppLink href={`/pages?url=${encodeURIComponent(link.url)}`}>Save this page…</AppLink></Button>}
        </Entry>
      ))}
    </LongList>
  )
}

function Entry({ label, value, children }: { label?: string; value: string; children: ReactNode }) {
  return (
    <div className="flex flex-wrap items-center gap-2 rounded-md border p-3 text-sm">
      <div className="min-w-0 basis-full break-all md:flex-1 md:basis-0">{label && <span className="font-medium">{label}: </span>}{value}</div>
      {children}
    </div>
  )
}

const None = ({ children }: { children: ReactNode }) => <p className="text-sm italic text-muted-foreground">{children}</p>
const Section = ({ title, children }: { title: string; children: ReactNode }) => (
  <Card>
    <CardContent className="space-y-3 p-5">
      <h2 className="text-lg font-semibold">{title}</h2>
      {children}
    </CardContent>
  </Card>
)
