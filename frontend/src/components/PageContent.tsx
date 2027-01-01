import { useCallback, useState } from 'react'
import { useLoad } from '../hooks/useLoad'
import api, { ApiError } from '../services/api'
import LoadFailed from './LoadFailed'
import LongText from './LongText'
import { Button } from './ui/button'
import { Card, CardContent } from './ui/card'

type View = 'text' | 'source'
const ALMOST_NOTHING = 200 // characters

/** What the page says. Always shown as plain text: it comes from strangers */
export default function PageContent({ id, url, hasSource }: { id: number; url: string; hasSource: boolean }) {
  const [view, setView] = useState<View>('text')
  return (
    <Card>
      <CardContent className="space-y-3 p-5">
        <h2 className="text-lg font-semibold">The page</h2>
        {!hasSource ? <p className="text-sm italic text-muted-foreground">The source of this page was not kept, because it was too large.</p> : (
          <>
            <div className="flex gap-2">
              {(['text', 'source'] as const).map(name => (
                <Button key={name} size="sm" variant={view === name ? 'default' : 'secondary'} aria-pressed={view === name} onClick={() => setView(name)}>
                  {name === 'text' ? 'Text' : 'Source'}
                </Button>
              ))}
            </div>
            <Loaded key={view} id={id} url={url} view={view} />
          </>
        )}
      </CardContent>
    </Card>
  )
}

function Loaded({ id, url, view }: { id: number; url: string; view: View }) {
  const load = useCallback(async (): Promise<string> => (await api.get(`/api/scrap/${view}/${id}/${encodeURIComponent(url)}`)).data[view], [id, url, view])
  const { data, error, reload } = useLoad(load)
  if (error !== null && view === 'text' && error instanceof ApiError && error.status === 500) return <p role="alert" className="text-sm">The text cannot be shown. Try the source.</p>
  if (error !== null) return <LoadFailed what={`the ${view}`} error={error} onRetry={reload} />
  if (data === null) return <p role="status" className="text-sm text-muted-foreground">Loading the {view}…</p>
  return (
    <>
      <p className="text-sm text-muted-foreground">
        {view === 'text' ? 'What a visitor reads. Hidden parts are left out; the source has them.' : 'The HTML as it was saved.'}
      </p>
      {view === 'text' && data.length < ALMOST_NOTHING && <p className="text-sm">This page has almost no text. It may be a bot check, a login or an error page.</p>}
      {data && <LongText text={data} />}
    </>
  )
}
