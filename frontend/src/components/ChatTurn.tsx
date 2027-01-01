import { useRef, useState } from 'react'
import { NAMES, isActive } from '../services/agents'
import api from '../services/api'
import { refusal } from '../services/limits'
import { Button } from './ui/button'
import AppLink from './AppLink'
import SaveToCase from './SaveToCase'
import { Decide, Details, Proposal, type Output } from './Proposals'

export type Finding = { claim: string; source: string; quote: string; url: string | null; title: string | null }
type Action = { type: 'scrape' | 'watch'; value: string }
export type Reply = { answer: string; findings: Finding[]; not_found: string; warnings?: string[]; actions?: Action[] }
export type Turn = {
  id: number
  created_at: number
  agent: string
  question: string
  status: string
  steps: { kind: string; detail: string }[] | null
  output: Reply | Output | null // a Reply from the investigator
  error: string | null
  /** It used a page that was hidden or deleted since. Only the question is left */
  removed?: boolean
}

const LOOKUPS: Record<string, string> = {
  list_sites: 'Listed your sites:',
  list_pages: 'Listed your pages:',
  search_pages: 'Searched your pages for',
  read_page: 'Read page',
  page_facts: 'Checked contacts and links of page',
  page_technical: 'Checked technical data of page',
  site_overview: 'Looked at the whole site',
  timeline: 'Built the timeline of',
  find_value: 'Looked for',
  list_values: 'Listed',
  related_sites: 'Looked for sites related to',
  compare_pages: 'Compared pages',
}

type Props = {
  turn: Turn
  onChange: () => void
  /** Makes a card for this address, which the user must confirm. Missing if that is not allowed here */
  onScrape?: (url: string) => Promise<void>
}

/** Answers and quotes can hold text of strangers: shown as text only, links lead only to our own pages */
export default function ChatTurn({ turn, onChange, onScrape }: Props) {
  const steps = turn.steps?.filter(s => LOOKUPS[s.kind]) ?? []
  const lines = steps.map((s, i) => <p key={i} className="break-words">{LOOKUPS[s.kind]} {s.detail}</p>)
  return (
    <div className="space-y-3 text-sm">
      <p className="ml-auto w-fit max-w-[85%] whitespace-pre-wrap break-words rounded-lg bg-neutral-200 px-4 py-2 dark:bg-neutral-800">
        {turn.agent !== 'investigator' && <b>@{turn.agent} </b>}{turn.question}
      </p>
      {isActive(turn) && (
        <div className="space-y-1 text-muted-foreground">
          {lines}
          <p className="animate-pulse">{turn.status === 'queued' ? 'Waiting for its turn…' : 'Working…'}</p>
        </div>
      )}
      {turn.removed && !isActive(turn) && <p className="italic text-muted-foreground">This used a page that was removed.</p>}
      {turn.status === 'cancelled' && !turn.removed && <p className="italic text-muted-foreground">Stopped.</p>}
      {turn.error && !turn.removed && <p className="text-danger">{turn.error}</p>}
      {turn.output && turn.agent !== 'investigator' && <AgentProposal turn={turn} onChange={onChange} />}
      {turn.output && turn.agent === 'investigator' && (
        <div className="max-w-[95%] space-y-3">
          <Answer output={turn.output as Reply} />
          <Actions id={turn.id} actions={(turn.output as Reply).actions ?? []} onScrape={onScrape} />
          {steps.length > 0 && (
            <details className="text-xs text-muted-foreground">
              <summary className="cursor-pointer">{steps.length} lookup(s)</summary>
              {lines}
            </details>
          )}
        </div>
      )}
    </div>
  )
}

export function Answer({ output }: { output: Reply }) {
  return (
    <>
      {output.warnings?.map((w, i) => <p key={i} className="break-words text-danger">Warning: {w}</p>)}
      {output.findings.length === 0 && <p role="note" className="rounded-md border border-yellow-500 p-3">No quote from a page backs this answer.</p>}
      <p className="whitespace-pre-wrap break-words">{output.answer}</p>
      {output.findings.map((f, i) => (
        <div key={i} className="space-y-1 rounded-md border p-3">
          <p className="break-words">{f.claim}</p>
          <p className="break-words text-muted-foreground">“{f.quote}”</p>
          {f.url
            ? <PageLink id={f.source} url={f.url} title={f.title} />
            : <p className="text-xs text-muted-foreground">From the lookup above</p>}
        </div>
      ))}
      {output.not_found && <p className="break-words text-muted-foreground">Not found: {output.not_found}</p>}
    </>
  )
}

export function PageLink({ id, url, title }: { id: string | number; url: string; title: string | null }) {
  return (
    <AppLink className="break-all text-xs underline" href={`/pages/${id}/${encodeURIComponent(url)}`}>
      Page {id}: {title || url}
    </AppLink>
  )
}

function AgentProposal({ turn, onChange }: { turn: Turn; onChange: () => void }) {
  const [open, setOpen] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const decide = async (approve: boolean, note: string) => {
    try {
      await api.post(`/api/admin/agents/runs/${turn.id}/decision`, { approve, note })
      setError(null)
      onChange()
    } catch (e) {
      setError((e as Error).message)
    }
  }
  return (
    <div className="max-w-[95%] space-y-2">
      <p className="font-medium">{NAMES[turn.agent] ?? turn.agent}</p>
      <Proposal output={turn.output as Output} />
      {turn.status === 'proposed' ? <Decide onDecide={decide} /> : <p className="font-medium capitalize">{turn.status}</p>}
      {error && <p role="alert" className="text-danger">{error}</p>}
      <button className="text-xs text-muted-foreground underline" onClick={() => setOpen(!open)}>{open ? 'Hide details' : 'Details'}</button>
      {open && <Details id={turn.id} />}
    </div>
  )
}

function Actions({ id, actions, onScrape }: { id: number; actions: Action[]; onScrape: Props['onScrape'] }) {
  const [message, setMessage] = useState<string | null>(null)
  const busy = useRef(false)

  const scrape = async (url: string) => {
    if (!onScrape || busy.current) return
    busy.current = true
    setMessage(null)
    try {
      await onScrape(url)
    } catch (e) {
      setMessage(refusal(e))
    }
    busy.current = false
  }

  const watch = async (value: string) => {
    try {
      await api.post('/api/watches', { kind: 'value', value })
      setMessage(`Watching ${value}`)
    } catch (e) {
      setMessage((e as Error).message)
    }
  }
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap gap-2">
        <SaveToCase item={{ run_id: id }} />
        {actions.map(a => a.type === 'watch' ? (
          <Button key={a.value} size="sm" variant="secondary" title={a.value} onClick={() => watch(a.value)}>
            Watch {short(a.value)}
          </Button>
        ) : onScrape ? (
          <Button key={a.value} size="sm" variant="secondary" title={a.value} onClick={() => scrape(a.value)}>
            Scrape {short(a.value.replace('http://', ''))}…
          </Button>
        ) : (
          <AppLink key={a.value} title={a.value} href={`/pages?url=${encodeURIComponent(a.value)}`} className="inline-flex h-8 items-center rounded-md bg-secondary px-3 text-xs text-secondary-foreground">
            Scrape {short(a.value.replace('http://', ''))}…
          </AppLink>
        ))}
      </div>
      {message && <p role="status" className="break-words text-xs text-muted-foreground">{message}</p>}
    </div>
  )
}

const short = (value: string) => (value.length > 22 ? `${value.slice(0, 10)}…${value.slice(-8)}` : value)
