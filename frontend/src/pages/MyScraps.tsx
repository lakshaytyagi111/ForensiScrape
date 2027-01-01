import { useEffect, useState } from 'react'
import api from '../services/api'
import ErrorPage from './ErrorPage'
import type { ScrapSession } from '../services/types'
import { cleanTitle, hostOf } from '../services/utils'
import { getAbout } from '../services/about'
import { useLoad } from '../hooks/useLoad'
import AddressWarning from '../components/AddressWarning'
import CopyButton from '../components/CopyButton'
import { Card, CardContent } from '../components/ui/card'
import { Button } from '../components/ui/button'
import {
  Database,
  Link as LinkIcon,
  Image as ImageIcon,
  Mail,
  ShieldAlert,
  type LucideIcon,
} from 'lucide-react'

/* ---------------- Component ---------------- */

const handleView = (sessionId: number, finalUrl?: string) => {
  if (!finalUrl) return;

  // IMPORTANT: encode the URL because it contains slashes
  const encodedUrl = encodeURIComponent(finalUrl);

  // Navigate using history API
  window.history.pushState({}, '', `/scrap-detail/${sessionId}/${encodedUrl}`)
  window.dispatchEvent(new PopStateEvent('popstate'))
};


const PAGE_SIZE = 50

export default function MyScraps() {
  const [data, setData] = useState<ScrapSession[]>([])
  const [loading, setLoading] = useState(true)
  const [showAll, setShowAll] = useState(false)
  const query = `/api/scrap/my-scraps?limit=${PAGE_SIZE}${showAll ? '' : '&latest=1'}`
  const [nextBefore, setNextBefore] = useState<number | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [failure, setFailure] = useState<unknown>(null)
  const { data: about } = useLoad(getAbout)

  const loadMore = () => {
    setError(null)
    api
      .get(`${query}&before=${nextBefore}`)
      .then(r => {
        setData(old => [...old, ...(r?.data ?? [])])
        setNextBefore(r?.next_before ?? null)
      })
      .catch((e: Error) => setError(e.message))
  }

  useEffect(() => {
    api
      .get(query)
      .then(r => {
        setData(r?.data || []);
        setNextBefore(r?.next_before ?? null);
      })
      .catch(setFailure)
      .finally(() => setLoading(false))
  }, [query])

  if (failure) return <ErrorPage error={failure} />

  return (
    <div className="px-6 py-6 space-y-6">
      {/* Header */}
      <div>
        <h1 className="text-2xl font-semibold">My Scraping Sessions</h1>
        <p className="text-sm text-muted-foreground mt-1">
          Overview of all completed scraping jobs
        </p>
        {about?.keep_pages_days && <p className="text-sm text-muted-foreground">Pages older than {about.keep_pages_days} days are deleted, except pages in a case.</p>}
        <label className="mt-3 flex items-center gap-2 text-sm">
          <input type="checkbox" checked={showAll} onChange={e => setShowAll(e.target.checked)} />
          Show earlier scrapes of the same address
        </label>
      </div>

      {/* Loading */}
      {loading ? (
        <Card>
          <CardContent className="py-20 flex flex-col items-center text-muted-foreground">
            <Database className="h-8 w-8 mb-3 animate-pulse" />
            Loading scraping sessions…
          </CardContent>
        </Card>
      ) : data.length === 0 ? (
        /* Empty */
        <Card>
          <CardContent className="py-20 flex flex-col items-center text-muted-foreground">
            <Database className="h-8 w-8 mb-3 opacity-50" />
            <p className="text-sm">No scraping sessions yet</p>
            <p className="text-xs mt-1">
              Start a new scrape to see results here
            </p>
          </CardContent>
        </Card>
      ) : (
        /* List */
        <div className="grid gap-4">
          <AddressWarning />
          {data.map(session => {
            const s = session.content_summary || {}
            const title = cleanTitle(s.title) || 'No title'

            return (
              <Card
                key={session.id}
                className="transition hover:bg-muted/40"
              >
                <CardContent className="p-5 space-y-4">
                  {/* Top row */}
                  <div className="flex items-start justify-between gap-4">
                    <div className="min-w-0 flex-1">
                      <h3
                        className="font-medium leading-snug line-clamp-2 break-all"
                        title={title}
                      >
                        {title}
                      </h3>

                      <p className="text-sm text-muted-foreground break-all">{hostOf(s.final_url)}</p>
                      <p className="text-xs text-muted-foreground mt-1">
                        {new Date(session.created_at).toLocaleString()}
                        {s.redirect_count
                          ? ` · ${s.redirect_count} redirect(s)`
                          : ''}
                        {session.earlier ? ` · ${session.earlier} earlier` : ''}
                      </p>
                    </div>
                  </div>

                  {/* Stats */}
                  <div className="flex flex-wrap gap-x-4 gap-y-2 text-sm">
                    <Stat
                      icon={LinkIcon}
                      label="URLs"
                      value={s.total_urls}
                    />
                    <Stat
                      icon={ImageIcon}
                      label="Images"
                      value={s.total_images}
                    />
                    <Stat
                      icon={Mail}
                      label="Emails"
                      value={s.total_regular_emails}
                    />
                    <Stat
                      icon={ShieldAlert}
                      label="Crypto"
                      value={s.total_crypto_addresses}
                    />
                  </div>

                  {/* Footer */}
                  <div className="flex justify-end gap-2 pt-2">
                    {s.final_url && <CopyButton value={s.final_url} label="Copy address" />}
                    <Button
                      size="sm"
                      variant="secondary"
                      onClick={() => handleView(session.id, s.final_url)}
                    >
                      View Results
                    </Button>
                  </div>
                </CardContent>
              </Card>
            )
          })}
        </div>
      )}

      {error && <p className="text-sm text-danger">{error}</p>}
      {nextBefore !== null && (
        <Button variant="secondary" onClick={loadMore}>
          Load more
        </Button>
      )}
    </div>
  )
}

/* ---------------- Small stat component ---------------- */

function Stat({
  icon: Icon,
  label,
  value,
}: {
  icon: LucideIcon
  label: string
  value?: number
}) {
  return (
    <div className="flex items-center gap-1 text-muted-foreground whitespace-nowrap">
      <Icon className="h-4 w-4" />
      <span>
        {value ?? 0} {label}
      </span>
    </div>
  )
}
