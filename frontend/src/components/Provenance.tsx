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
export default function Provenance({ capture }: { capture: Capture | null }) {
  return (
    <Card>
      <CardContent className="p-5 space-y-2 text-sm">
        <h2 className="text-lg font-semibold">Provenance</h2>
        {!capture ? (
          <p className="italic text-muted-foreground">Not recorded for this older scrape.</p>
        ) : (
          <>
            <p><strong>Fetched (UTC):</strong> {capture.fetched_at.replace('T', ' ').replace('Z', '')}</p>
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
      </CardContent>
    </Card>
  )
}
