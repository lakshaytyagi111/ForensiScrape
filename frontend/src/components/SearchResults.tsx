import { useCallback, useState } from 'react'
import { useLoad } from '../hooks/useLoad'
import api, { ApiError } from '../services/api'
import { kindName } from '../services/contacts'
import { timeText } from '../services/time'
import AddressWarning from './AddressWarning'
import AppLink from './AppLink'
import LoadFailed from './LoadFailed'
import LongList from './LongList'
import PageRow from './PageRow'
import { Button } from './ui/button'

type Found = { id: number; url: string; title: string | null; host: string; saved_at: string; versions: number }
type Value = Found & { kind: string; chain: string | null; value: string }
type Answer = {
  pages: Found[]
  total: number
  /** Only with the first part */
  values: Value[]
  values_cut?: boolean
  /** The page with this number */
  page: Found | null
  /** Of a site: how many of its pages the crawler saved */
  from_crawler: number | null
  library_full: boolean
}

const facts = (page: Found) => [`Page ${page.id}`, `Saved ${timeText(page.saved_at)}`, page.versions > 1 ? `${(page.versions - 1).toLocaleString()} earlier` : null]
const many = (n: number) => (n === 1 ? '1 page' : `${n.toLocaleString()} pages`)

/** ?q= searches the own library, ?site= lists the pages of one host. Give it a key: the words never change while it is open */
export default function SearchResults({ q, site }: { q: string } & { site?: undefined } | { q?: undefined; site: string }) {
  const query = site === undefined ? `q=${encodeURIComponent(q)}` : `site=${encodeURIComponent(site)}`
  const load = useCallback(async (): Promise<Answer> => (await api.get(`/api/search?${query}`)).data, [query])
  const { data, error, reload } = useLoad(load)
  const [more, setMore] = useState<Found[]>([])
  const [failed, setFailed] = useState<unknown>(null)
  const pages = data ? [...data.pages, ...more] : []
  const showMore = async () => {
    setFailed(null)
    try {
      const next: Answer = (await api.get(`/api/search?${query}&offset=${pages.length}`)).data
      setMore(old => [...old, ...next.pages])
    } catch (e) {
      setFailed(e)
    }
  }
  const nothing = data && !data.total && !data.values.length && !data.page
  const tooShort = error instanceof ApiError && error.status === 400
  return (
    <div className="space-y-6">
      <div className="space-y-2 text-sm">
        <h1 className="text-2xl font-semibold [overflow-wrap:anywhere]">{site === undefined ? `Results for “${q}”` : `Pages of ${site}`}</h1>
        <p><AppLink className="underline" href="/pages">All saved pages</AppLink></p>
        {site === undefined ? (
          <p className="text-muted-foreground">
            Titles, addresses, and the wallets and contacts found on your pages are searched. The text of the pages is not, so a word may be on a page
            although it is missing here. <AppLink className="underline" href={`/chat?ask=${encodeURIComponent(`Which pages contain ${q}?`)}`}>Ask the chat to search the text</AppLink>
          </p>
        ) : data && <p className="text-muted-foreground">{many(data.total)}{data.from_crawler ? `, ${data.from_crawler.toLocaleString()} of them from the crawler` : ''}</p>}
        {data?.library_full && <p>Only your newest 5,000 pages are searched.</p>}
        <p role="status" className={data ? 'sr-only' : 'text-muted-foreground'}>
          {data ? (nothing ? 'Nothing found' : `${data.values.length} values and ${many(data.total)} found`) : error === null && 'Searching…'}
        </p>
      </div>
      {error !== null && (tooShort ? <p role="alert" className="text-sm">{(error as Error).message}</p> : <LoadFailed what="the results" error={error} onRetry={reload} />)}
      {nothing && (
        <p className="text-sm">
          {site === undefined ? `Nothing found for “${q}”. ` : 'No pages of this site. '}Only your own saved pages, and crawled pages approved for you, are searched.
        </p>
      )}
      {data && !nothing && <AddressWarning />}

      {data?.page && (
        <section aria-labelledby="by-number" className="space-y-3">
          <h2 id="by-number" className="text-lg font-semibold">Page {data.page.id}</h2>
          <ul className="rounded-lg border bg-card"><PageRow {...data.page} facts={facts(data.page)} /></ul>
        </section>
      )}
      {data && data.values.length > 0 && (
        <section aria-labelledby="by-value" className="space-y-3">
          <h2 id="by-value" className="text-lg font-semibold">Found on your pages ({data.values.length.toLocaleString()})</h2>
          {data.values_cut && <p className="text-sm">Only the newest 300 are shown. Type more of the value.</p>}
          <LongList items={data.values} textOf={v => `${v.value} ${v.title ?? ''} ${v.url}`}>
            {shown => (
              <ul className="divide-y rounded-lg border bg-card">
                {shown.map((v, i) => (
                  <PageRow key={i} {...v} facts={facts(v)}>
                    <p className="break-all"><span className="text-muted-foreground">{v.chain ?? kindName(v.kind)}: </span>{v.value}</p>
                  </PageRow>
                ))}
              </ul>
            )}
          </LongList>
        </section>
      )}
      {data && data.total > 0 && (
        <section aria-labelledby="by-title" className="space-y-3">
          <h2 id="by-title" className="text-lg font-semibold">{site === undefined ? `Titles and addresses (${data.total.toLocaleString()})` : 'Pages'}</h2>
          <ul className="divide-y rounded-lg border bg-card">{pages.map(page => <PageRow key={page.id} {...page} facts={facts(page)} />)}</ul>
          {failed !== null && <LoadFailed what="more pages" error={failed} onRetry={showMore} />}
          {failed === null && pages.length < data.total && <Button variant="secondary" onClick={showMore}>Show {Math.min(50, data.total - pages.length)} more</Button>}
        </section>
      )}
    </div>
  )
}
