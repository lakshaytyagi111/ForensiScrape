import { useState } from 'react'
import { Play, Square } from 'lucide-react'
import { useLoad } from '../hooks/useLoad'
import api, { ApiError } from '../services/api'
import { Card, CardContent } from '../components/ui/card'
import { Button } from '../components/ui/button'
import { NAMES } from '../services/agents'
import AppLink from '../components/AppLink'
import LoadFailed from '../components/LoadFailed'
import Proposals from '../components/Proposals'
import ErrorPage from './ErrorPage'

type Settings = {
  enabled: boolean
  auto_triage: boolean
  auto_forums: boolean
  model: string
  max_runs_per_day: number
  runs_today: number
}
type Overview = { settings: Settings; models: string[]; problem: string | null }
type Description = {
  name: string
  may: string
  may_not: string
  max_calls: number
  max_minutes: number
  keep_days: number | null
  instructions: string
}

const getOverview = async (): Promise<Overview> => (await api.get('/api/admin/agents')).data
const getDescriptions = async (): Promise<Description[]> => (await api.get('/api/admin/agents/descriptions')).data

const field = 'w-full rounded-md border border-input bg-background px-3 py-2 text-sm'

export default function Agents() {
  const { data: overview, error: failure, reload } = useLoad(getOverview, 4000)
  const [error, setError] = useState<string | null>(null)

  /** Runs a change and reloads. Returns whether it worked. */
  const act = async (change: () => Promise<unknown>) => {
    try {
      await change()
      setError(null)
      await reload()
      return true
    } catch (e) {
      setError((e as Error).message)
      return false
    }
  }

  const status = failure instanceof ApiError ? failure.status : null
  if (failure && (!overview || status === 401 || status === 403)) {
    return <ErrorPage error={failure} retrying={status !== 401 && status !== 403} />
  }
  if (!overview) return <><h1 className="text-2xl font-semibold">Agents</h1><p className="mt-3 text-sm text-muted-foreground">Loading…</p></>

  const { settings, models, problem } = overview
  const save = (changes: Partial<Settings>) => act(() => api.put('/api/admin/agents', changes))
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold">Agents</h1>
        <p className="text-sm text-muted-foreground mt-1">
          They read saved pages with a model on your own computer and make proposals. Nothing changes until you approve one.
          Talk to them in the <AppLink className="underline" href="/chat">chat</AppLink>. Start and Stop apply there too.
        </p>
      </div>
      {error && <p role="alert" className="text-sm text-danger">{error}</p>}
      {failure !== null && <LoadFailed what="the current state" error={failure} onRetry={reload} />}

      <Card>
        <CardContent className="space-y-3 p-5">
          <h2 className="text-lg font-semibold">Proposals</h2>
          <Proposals />
        </CardContent>
      </Card>

      <Card>
        <CardContent className="p-5 space-y-4 text-sm">
          <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
            <span className="font-medium">{settings.enabled ? 'On' : 'Off'}</span>
            <span>{settings.runs_today} of {settings.max_runs_per_day} tasks today</span>
            <Button
              className="ml-auto"
              variant={settings.enabled ? 'destructive' : 'default'}
              onClick={() => save({ enabled: !settings.enabled })}
            >
              {settings.enabled ? <><Square /> Stop</> : <><Play /> Start</>}
            </Button>
          </div>
          {problem && <p className="text-danger">{problem}</p>}
          <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
            <label className="flex items-center gap-2">
              Model
              <select className={field} value={settings.model} onChange={e => save({ model: e.target.value })}>
                {!models.includes(settings.model) && <option>{settings.model}</option>}
                {models.map(m => <option key={m}>{m}</option>)}
              </select>
            </label>
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={settings.auto_triage} onChange={e => save({ auto_triage: e.target.checked })} />
              Triage new sites automatically
            </label>
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={settings.auto_forums} onChange={e => save({ auto_forums: e.target.checked })} />
              Map crawled forums automatically
            </label>
          </div>
        </CardContent>
      </Card>

      <Descriptions />
    </div>
  )
}

function Descriptions() {
  const { data: agents, error, reload } = useLoad(getDescriptions)
  return (
    <Card>
      <CardContent className="p-5 space-y-3 text-sm">
        <h2 className="text-lg font-semibold">What each agent may do</h2>
        {error !== null && <LoadFailed what="the descriptions" error={error} onRetry={reload} />}
        {!agents && error === null && <p className="text-muted-foreground">Loading…</p>}
        {agents?.length === 0 && <p className="italic text-muted-foreground">No agents.</p>}
        {agents?.map(a => (
          <div key={a.name} className="space-y-1">
            <p className="font-medium">{NAMES[a.name] ?? a.name}</p>
            <p>May: {a.may}</p>
            <p>May not: {a.may_not}</p>
            <p className="text-muted-foreground">
              At most {a.max_calls} model calls and {a.max_minutes} minutes{a.keep_days && `. Results are deleted after ${a.keep_days} days unless approved`}
            </p>
            <details>
              <summary className="cursor-pointer text-muted-foreground">Its instructions and skills</summary>
              <pre className="mt-2 whitespace-pre-wrap break-words text-xs">{a.instructions}</pre>
            </details>
          </div>
        ))}
      </CardContent>
    </Card>
  )
}
