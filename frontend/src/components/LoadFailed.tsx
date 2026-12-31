import { Button } from './ui/button'

/** Shown where a list would be. An empty list would look as if there were nothing */
export default function LoadFailed({ what, error, onRetry }: { what: string; error: unknown; onRetry: () => void }) {
  return (
    <div role="alert" className="flex flex-wrap items-center gap-3 text-sm">
      <p className="text-danger">Could not load {what}: {(error as Error).message}</p>
      <Button size="sm" variant="secondary" onClick={onRetry}>Try again</Button>
    </div>
  )
}
