import { useState } from 'react'
import { saveFile } from '../services/api'
import { timeText } from '../services/time'
import { Button } from './ui/button'
import { Card, CardContent } from './ui/card'

export type Capture = {
  fetched_at: string
  body_sha256: string
  body_bytes: number
  charset: string
  is_exact: boolean
  /** Files inside the page (`data:` addresses) that were not saved */
  removed_data: number
  /** Of the saved text in UTF-8. Missing for older scrapes */
  saved_sha256: string | null
  response_headers: [string, string][]
}

/** What was received, and when: lets somebody else verify the evidence */
export default function Provenance({ capture, file }: { capture: Capture | null; file: { id: number; url: string } | null }) {
  return (
    <Card>
      <CardContent className="p-5 space-y-2 text-sm">
        <h2 className="text-lg font-semibold">Proof</h2>
        {!capture ? (
          <p className="italic text-muted-foreground">Time and hash were not recorded for this older page.</p>
        ) : (
          <>
            <p><strong>Fetched:</strong> {timeText(capture.fetched_at)}</p>
            <p className="break-all"><strong>SHA-256 of the page as received:</strong> <code>{capture.body_sha256}</code></p>
            <p><strong>Size:</strong> {capture.body_bytes.toLocaleString()} bytes ({capture.charset})</p>
            {!capture.is_exact && (
              <p className="text-muted-foreground">
                {capture.removed_data > 0
                  ? `${capture.removed_data} embedded ${capture.removed_data === 1 ? 'file was' : 'files were'} removed before saving, because files are never kept.`
                  : 'The page contained invalid characters.'}{' '}
                So the saved HTML does not reproduce this hash.
              </p>
            )}
            {!capture.is_exact && capture.saved_sha256 && (
              <p className="break-all"><strong>SHA-256 of the saved copy (its text in UTF-8):</strong> <code>{capture.saved_sha256}</code></p>
            )}
            <details>
              <summary className="cursor-pointer">Response headers</summary>
              <pre className="mt-2 text-xs whitespace-pre-wrap break-all bg-muted/50 p-3 rounded-md">
                {capture.response_headers.map(([name, value]) => `${name}: ${value}`).join('\n')}
              </pre>
            </details>
          </>
        )}
        {file && <Download {...file} capture={capture} />}
      </CardContent>
    </Card>
  )
}

function Download({ id, url, capture }: { id: number; url: string; capture: Capture | null }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const save = async () => {
    if (busy) return
    setBusy(true)
    setError(null)
    try {
      await saveFile(`/api/scrap/file/${id}/${encodeURIComponent(url)}`, `page-${id}.html.txt`)
    } catch (e) {
      setError((e as Error).message)
    }
    setBusy(false)
  }
  return (
    <div className="space-y-2 border-t pt-3">
      <Button size="sm" variant="secondary" aria-disabled={busy} onClick={save}>{busy ? 'Loading the file…' : 'Download as a text file'}</Button>
      {error && <p role="alert" className="text-danger">The file could not be loaded: {error}</p>}
      <p className="text-muted-foreground">
        {capture?.is_exact && 'The file has exactly the bytes that were received. Its SHA-256 is the one above. '}
        {capture && !capture.is_exact && capture.saved_sha256 && 'The file is the saved copy. Its SHA-256 is the second one above. '}
        {(!capture || (!capture.is_exact && !capture.saved_sha256)) && 'The file is the saved copy. No hash was recorded for it. '}
        Read it in a text editor. In a browser it could load pictures from the internet without Tor.
      </p>
    </div>
  )
}
