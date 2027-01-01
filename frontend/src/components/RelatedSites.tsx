import { useEffect, useState } from 'react'
import api from '../services/api'
import { closestLayout } from '../services/similarity'
import { timeText } from '../services/time'
import AppLink from './AppLink'
import { Card, CardContent } from './ui/card'

type Relation =
  | 'likely_mirror'
  | 'possible_clone'
  | 'same_content'
  | 'possible_same_operator'

type RelatedSite = {
  session_id: number
  host: string
  final_url: string
  title: string | null
  fetched_at: string
  relation: Relation
  layout_similarity: number | null
  plain_layout_similarity: number | null
  text_similarity: number | null
  same_operator_hints: Record<string, string[]>
  different_operator_hints: string[]
  shared_forms: number
  shared_assets: string[]
}

type SameStructure = {
  session_id: number
  host: string
  final_url: string
  title: string | null
  page_types: number
  matching_page_types: number
  their_page_types: number
  their_matching_page_types: number
  layout_similarity: number | null
  plain_layout_similarity: number | null
  renamed_classes: boolean
}

const RELATIONS: Record<Relation, { label: string; badge: string; meaning: string }> = {
  likely_mirror: {
    label: 'Possible mirror',
    badge: 'bg-secondary text-secondary-foreground',
    meaning: 'Looks the same and shares contact or payment details. A clone can copy these too.',
  },
  possible_clone: {
    label: 'Possible clone',
    badge: 'bg-red-100 text-red-800',
    meaning: 'Looks the same but uses different payment details or PGP key. Typical of phishing copies.',
  },
  same_content: {
    label: 'Same content',
    badge: 'bg-blue-100 text-blue-800',
    meaning: 'The text is nearly the same. Nothing found about who runs it.',
  },
  possible_same_operator: {
    label: 'Possible same operator',
    badge: 'bg-yellow-100 text-yellow-800',
    meaning: 'Looks different but shares contact or payment details.',
  },
}

const percent = (value: number | null) => (value === null ? 'not comparable' : `${Math.round(value * 100)}%`)

/** Other addresses that may be the same site, from fingerprints of saved scrapes. captured: this page has a fingerprint */
export default function RelatedSites({ sessionId, finalUrl, captured }: { sessionId: string; finalUrl: string; captured: boolean }) {
  const [sites, setSites] = useState<RelatedSite[] | null>(null)
  const [structure, setStructure] = useState<SameStructure[]>([])
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!captured) return
    api
      .get(`/api/scrap/related/${sessionId}/${encodeURIComponent(finalUrl)}`)
      .then(r => {
        setStructure(r?.structure ?? [])
        setSites(r?.data ?? [])
      })
      .catch((e: Error) => setError(e.message))
  }, [sessionId, finalUrl, captured])

  if (!captured) {
    return (
      <Card>
        <CardContent className="p-5 space-y-3">
          <h2 className="text-lg font-semibold">Related sites</h2>
          <p className="text-sm italic text-muted-foreground">Not compared: this page was saved before comparison existed.</p>
        </CardContent>
      </Card>
    )
  }
  return (
    <Card>
      <CardContent className="p-5 space-y-3">
        <h2 className="text-lg font-semibold">Related sites</h2>
        <p className="text-sm text-muted-foreground">
          Automatic comparison with other saved pages. These are leads to check, not findings.
        </p>
        <h3 className="font-medium">Same content or contact details</h3>
        {error && <p className="text-sm text-danger">{error}</p>}
        {!error && !sites && <p className="text-sm text-muted-foreground">Comparing…</p>}
        {sites?.length === 0 && (
          <p className="text-sm italic text-muted-foreground">None found.</p>
        )}
        {sites?.map(site => {
          const relation = RELATIONS[site.relation]
          return (
            <div key={site.session_id} className="border rounded-md p-3 text-sm space-y-1">
              <div className="flex items-start justify-between gap-3">
                <AppLink
                  href={`/pages/${site.session_id}/${encodeURIComponent(site.final_url)}`}
                  className="font-medium break-all hover:underline"
                >
                  {site.host}
                </AppLink>
                <span className={`px-2 py-1 rounded text-xs shrink-0 ${relation.badge}`}>
                  {relation.label}
                </span>
              </div>
              <p>{relation.meaning}</p>
              <p className="text-muted-foreground">
                Layout {percent(closestLayout(site))} · Text {percent(site.text_similarity)} ·{' '}
                {site.shared_forms} shared form(s) · {site.shared_assets.length} shared file(s) · fetched{' '}
                {timeText(site.fetched_at)}
              </p>
              {Object.entries(site.same_operator_hints).map(([kind, values]) => (
                <p key={kind} className="break-all">
                  Shared {kind}: <code className="text-xs">{values.slice(0, 5).join(', ')}</code>
                  {values.length > 5 && ` and ${values.length - 5} more`}
                </p>
              ))}
              {site.different_operator_hints.length > 0 && (
                <p>Different: {site.different_operator_hints.join(', ')}</p>
              )}
            </div>
          )
        })}
        {sites && (
          <>
            <h3 className="font-medium pt-2">Same structure, other content</h3>
            <p className="text-sm text-muted-foreground">
              Built the same way. Usually the same software or template, which does not mean the same owner.
            </p>
            {structure.length === 0 && <p className="text-sm italic text-muted-foreground">None found.</p>}
          </>
        )}
        {structure.map(site => (
          <div key={site.session_id} className="border rounded-md p-3 text-sm space-y-1">
            <AppLink
              href={`/pages/${site.session_id}/${encodeURIComponent(site.final_url)}`}
              className="font-medium break-all hover:underline"
            >
              {site.host}
            </AppLink>
            {site.title && <p className="break-words">{site.title}</p>}
            <p className="text-muted-foreground">
              {site.matching_page_types} of {site.page_types} page types here match, {site.their_matching_page_types} of{' '}
              {site.their_page_types} there · Closest page: {percent(site.layout_similarity)} with class names,{' '}
              {percent(site.plain_layout_similarity)} without
            </p>
            {site.renamed_classes && <p>The class names differ, the structure does not.</p>}
          </div>
        ))}
      </CardContent>
    </Card>
  )
}
