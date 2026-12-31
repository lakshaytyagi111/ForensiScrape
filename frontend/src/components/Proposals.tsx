import { useCallback, useEffect, useState } from 'react'
import { NAMES } from '../services/agents'
import { useLoad } from '../hooks/useLoad'
import api from '../services/api'
import LoadFailed from './LoadFailed'
import { Button } from './ui/button'
import { Input } from './ui/input'

type Quote = { source: string; quote: string }
export type Output = {
  action: string
  warnings?: string[]
  evidence?: Quote[]
  reason?: string
  summary?: string
  answer?: string
  not_found?: string
  unproven?: boolean
  verdict?: string
  rules?: Record<string, string>
  is_forum?: boolean
  tested?: Record<string, number>
  measurements?: {
    shared_identifiers: string[]
    /** Too common to mean anything. Runs of older versions do not have it */
    common_identifiers?: string[]
    copied_passages: string[]
    style_closer_than: number
    topics_closer_than: number
    compared_with: number
  }
  findings?: (Quote & { claim: string })[]
  for_link?: (Quote & { point: string })[]
  against_link?: { point: string }[]
}
type Run = {
  id: number
  agent: string
  subject: string
  status: string
  error: string | null
  output: Output | null
  requested_by: string
  created_at: number
  expires_at: number | null
}
type Detail = {
  model: string | null
  prompt_version: string | null
  tokens_in: number
  tokens_out: number
  steps: { kind: string; detail: string }[] | null
  decided_by: string | null
  decision_note: string | null
  preview: { url: string; posts: { username: string | null; date: string | null; text: string }[] } | null
}
const TABS: [string, string][] = [
  ['proposed', 'To decide'],
  ['queued,running', 'Waiting'],
  ['approved', 'Approved'],
  ['rejected,cancelled', 'Rejected'],
  ['failed', 'Failed'],
]
const getCounts = async (): Promise<Record<string, number>> => (await api.get('/api/admin/agents')).data.counts
const time = (seconds: number) => new Date(seconds * 1000).toLocaleString()

/** What the agents propose by themselves. Proposals asked for in a chat stay in that chat. */
export default function Proposals() {
  const [tab, setTab] = useState(TABS[0][0])
  const [open, setOpen] = useState<number | null>(null)
  const [error, setError] = useState<string | null>(null)

  const counts = useLoad(getCounts, 5000)
  const getRuns = useCallback(
    async (): Promise<{ runs: Run[]; more: boolean }> => (await api.get(`/api/admin/agents/runs?status=${tab}`)).data, [tab])
  const { data, error: failure, reload } = useLoad(getRuns, 5000)

  const act = async (change: () => Promise<unknown>) => {
    try {
      await change()
      setError(null)
      await Promise.all([reload(), counts.reload()])
    } catch (e) {
      setError((e as Error).message)
    }
  }
  const count = (key: string) => key.split(',').reduce((sum, s) => sum + (counts.data?.[s] ?? 0), 0)
  return (
    <div className="space-y-4">
      <p className="text-sm text-muted-foreground">What the agents propose by themselves. Nothing changes until you approve it.</p>
      <div className="flex flex-wrap gap-2">
        {TABS.map(([key, label]) => (
          <Button key={key} size="sm" variant={tab === key ? 'default' : 'secondary'} onClick={() => { setTab(key); setOpen(null); setError(null) }}>
            {label}{counts.data && ` (${count(key)})`}
          </Button>
        ))}
      </div>
      {error && <p role="alert" className="text-sm text-danger">{error}</p>}
      {failure !== null && <LoadFailed what="the proposals" error={failure} onRetry={reload} />}
      {!data && failure === null && <p className="text-sm text-muted-foreground">Loading…</p>}
      {data?.runs.length === 0 && <p className="text-sm italic text-muted-foreground">Nothing here.</p>}
      <ul className="divide-y">
        {data?.runs.map(run => (
          <li key={run.id} className="py-3 text-sm space-y-2">
            <button className="block w-full text-left" onClick={() => setOpen(open === run.id ? null : run.id)}>
              <span className="font-medium">{NAMES[run.agent] ?? run.agent}</span>{' '}
              <span className="break-all">{run.subject}</span>
              <span className="block text-xs text-muted-foreground">
                {run.status} · asked by {run.requested_by} · {time(run.created_at)}
                {run.expires_at && run.status !== 'approved' && ` · deleted on ${time(run.expires_at)} unless approved`}
              </span>
            </button>
            {run.error && <p className="text-danger">{run.error}</p>}
            {run.output && <Proposal output={run.output} />}
            {run.status === 'proposed' && (
              <Decide onDecide={(approve, note) => act(() => api.post(`/api/admin/agents/runs/${run.id}/decision`, { approve, note }))} />
            )}
            {(run.status === 'queued' || run.status === 'running') && (
              <Button size="sm" variant="secondary" onClick={() => act(() => api.post(`/api/admin/agents/runs/${run.id}/cancel`))}>Cancel</Button>
            )}
            {open === run.id && <Details id={run.id} />}
          </li>
        ))}
      </ul>
      {data?.more && <p className="text-xs text-muted-foreground">Only the newest 30 are shown.</p>}
    </div>
  )
}

function Source({ item }: { item: Quote }) {
  const label = /^\d+$/.test(item.source) ? `page ${item.source}` : item.source
  return <span className="block text-muted-foreground break-words">“{item.quote}” ({label})</span>
}

/** Page text in here comes from strangers: always shown as text, never as HTML or a link */
export function Proposal({ output }: { output: Output }) {
  const facts = output.measurements
  return (
    <div className="rounded-md border p-3 space-y-2">
      {output.warnings?.map((w, i) => <p key={i} className="text-danger break-words">Warning: {w}</p>)}
      {output.verdict && <p className="font-medium">Result: {output.verdict.replace('_', ' ')}</p>}
      {(output.reason || output.summary || output.answer) && <p>{output.reason || output.summary || output.answer}</p>}
      {output.unproven && <p className="text-danger">No quote proves this answer.</p>}
      {output.not_found && <p>Not found: {output.not_found}</p>}
      {output.evidence?.map((e, i) => <Source key={i} item={e} />)}
      {output.findings?.map((f, i) => <div key={i}>{f.claim}<Source item={f} /></div>)}
      {facts && (
        <p>
          Shared wallets or contacts: {facts.shared_identifiers.join(', ') || 'none'} ·
          {facts.common_identifiers && ` Shared, but others posted it too: ${facts.common_identifiers.join(', ') || 'none'} ·`} Copied text: {facts.copied_passages.length || 'none'} ·
          Style closer than {facts.style_closer_than} and topics closer than {facts.topics_closer_than} of {facts.compared_with} other accounts
        </p>
      )}
      {output.for_link?.map((p, i) => <div key={i}>For: {p.point}<Source item={p} /></div>)}
      {output.against_link?.map((p, i) => <p key={i}>Against: {p.point}</p>)}
      {output.rules && (
        <p className="break-words">
          Post <code>{output.rules.post}</code> · user <code>{output.rules.username}</code> · date <code>{output.rules.date || 'not found'}</code>
          {output.tested && ` · tested on ${output.tested.posts} posts of ${output.tested.authors} authors`}
        </p>
      )}
      {output.action && <p className="font-medium break-words">If you approve: {output.action}</p>}
    </div>
  )
}

export function Decide({ onDecide }: { onDecide: (approve: boolean, note: string) => Promise<unknown> }) {
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const decide = async (approve: boolean) => {
    setBusy(true)
    await onDecide(approve, note)
    setBusy(false)
  }
  return (
    <div className="flex flex-wrap gap-2">
      <Input className="w-64" maxLength={500} placeholder="Note (optional)" aria-label="Note" value={note} onChange={e => setNote(e.target.value)} />
      <Button size="sm" disabled={busy} onClick={() => decide(true)}>Approve</Button>
      <Button size="sm" disabled={busy} variant="destructive" onClick={() => decide(false)}>Reject</Button>
    </div>
  )
}

export function Details({ id }: { id: number }) {
  const [run, setRun] = useState<Detail | null>(null)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    api.get(`/api/admin/agents/runs/${id}`).then(r => setRun(r.data)).catch((e: Error) => setError(e.message))
  }, [id])
  if (error) return <p className="text-danger">{error}</p>
  if (!run) return <p className="text-muted-foreground">Loading…</p>
  return (
    <div className="text-xs text-muted-foreground space-y-1 break-words">
      {run.preview && (
        <div className="text-sm text-foreground">
          What the rules find on {run.preview.url}:
          {run.preview.posts.map((p, i) => <p key={i}><b>{p.username ?? 'no name'}</b> ({p.date ?? 'no date'}): {p.text}</p>)}
        </div>
      )}
      {run.steps?.map((s, i) => <p key={i}>{s.kind}: {s.detail}</p>)}
      <p>
        Model {run.model ?? 'not used yet'}, instructions {run.prompt_version ?? 'unknown'}, {run.tokens_in} tokens read, {run.tokens_out} written
      </p>
      {run.decided_by && <p>Decided by {run.decided_by}{run.decision_note && `: ${run.decision_note}`}</p>}
    </div>
  )
}
