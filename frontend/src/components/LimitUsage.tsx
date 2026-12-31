import { useEffect, useRef } from 'react'
import { useLoad } from '../hooks/useLoad'
import { getLimits, usageText } from '../services/limits'
import type { LimitName } from '../services/limits'
import LoadFailed from './LoadFailed'

/** What the user has used of the own limits. Loads again when `version` changes. The server decides, not this text. */
export default function LimitUsage({ names, version }: { names: LimitName[]; version?: unknown }) {
  const { data, error, reload } = useLoad(getLimits)
  const shown = useRef(version)
  useEffect(() => {
    if (shown.current === version) return
    shown.current = version
    reload()
  }, [version, reload])

  if (error !== null && !data) return <LoadFailed what="your limits" error={error} onRetry={reload} />
  if (!data) return <p className="text-xs text-muted-foreground">Loading your limits…</p>
  return (
    <ul aria-label="Your limits" className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
      {data.filter(limit => names.includes(limit.name)).map(limit => (
        <li key={limit.name} className={limit.limit !== 'unlimited' && limit.used >= limit.limit ? 'font-medium text-foreground' : ''}>
          {usageText(limit)}
        </li>
      ))}
    </ul>
  )
}
