import type { ReactNode } from 'react'
import { cleanTitle, hostOf } from '../services/utils'
import AppLink from './AppLink'
import CopyButton from './CopyButton'
import SaveToCase from './SaveToCase'

type Props = { id: number; url: string | undefined; title: string | null | undefined; facts: (string | null)[]; children?: ReactNode }

/** One saved page in a list. Title and address come from strangers, so they are text */
export default function PageRow({ id, url, title, facts, children }: Props) {
  const name = cleanTitle(title) || 'Page without a title'
  return (
    <li className="flex flex-wrap items-center gap-x-4 gap-y-2 p-4">
      <div className="min-w-0 basis-full text-sm sm:flex-1 sm:basis-0">
        {children}
        {url
          ? <AppLink className="line-clamp-2 font-medium [overflow-wrap:anywhere] hover:underline" href={`/pages/${id}/${encodeURIComponent(url)}`}>{name}</AppLink>
          : <span className="line-clamp-2 font-medium [overflow-wrap:anywhere]">{name}</span>}
        <p className="break-all text-muted-foreground">{hostOf(url)}</p>
        <p className="text-xs text-muted-foreground">{facts.filter(Boolean).join(' · ')}</p>
      </div>
      <SaveToCase item={{ session_id: id }} />
      {url && <CopyButton value={url} label="Copy address" />}
    </li>
  )
}
