import { useEffect, useId, useRef, useState } from 'react'
import type { FormEvent, ReactNode } from 'react'
import { useLoad } from '../hooks/useLoad'
import ErrorPage from '../pages/ErrorPage'
import { ApiError } from '../services/api'
import { changesOf, getSettings, PUBLIC_NOTE, saveSettings } from '../services/installSettings'
import type { Settings } from '../services/installSettings'
import { draftsOf, valuesOf } from '../services/limits'
import type { LimitName, LimitValue } from '../services/limits'
import { askBeforeLeaving } from '../services/unsaved'
import AppLink from './AppLink'
import LimitFields from './LimitFields'
import LoadFailed from './LoadFailed'
import TextField from './TextField'
import { Button } from './ui/button'
import { Card, CardContent } from './ui/card'

export default function InstallSettings() {
  const { data, error, reload } = useLoad(getSettings)
  if (error instanceof ApiError && [401, 403].includes(error.status)) return <ErrorPage error={error} />
  if (error !== null) return <LoadFailed what="the settings" error={error} onRetry={reload} />
  if (!data) return <p className="text-sm text-muted-foreground">Loading…</p>
  return <Form initial={data} />
}

function Form({ initial }: { initial: Settings }) {
  const [saved, setSaved] = useState(initial)
  const [draft, setDraft] = useState(initial)
  const [limits, setLimits] = useState(() => draftsOf(initial))
  const [message, setMessage] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [missing, setMissing] = useState(false)
  const [busy, setBusy] = useState(false)
  const form = useRef<HTMLFormElement>(null)
  const changes = changesOf(saved, { ...draft, ...(valuesOf(limits) as Record<LimitName, LimitValue>) }) // nobody can choose "default" here
  const dirty = Object.keys(changes).length > 0
  useEffect(() => (dirty ? askBeforeLeaving('Leave without saving the settings?') : undefined), [dirty])

  const change = (part: Partial<Settings>) => {
    setDraft({ ...draft, ...part })
    setMessage(null)
  }

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (busy) return
    setError(null)
    setMissing(false)
    if (!dirty) return setMessage('Nothing has changed')
    setBusy(true)
    try {
      const now = await saveSettings(changes)
      setSaved(now)
      setDraft(now)
      setLimits(draftsOf(now))
      setMessage('Saved')
    } catch (err) {
      const refused = err as ApiError
      setError(refused.code === 'operator_missing'
        ? 'Not saved. While registration is open, the name and contact of the operator are needed, so that people know who runs this installation.'
        : refused.message)
      if (refused.code === 'operator_missing') {
        setMissing(true)
        form.current?.querySelector<HTMLInputElement>(draft.operator_name.trim() ? '[name=operator_contact]' : '[name=operator_name]')?.focus()
      }
    } finally {
      setBusy(false)
    }
  }
  const needed = (value: string) => (missing && !value.trim() ? 'Needed while registration is open' : undefined)

  return (
    <Card>
      <CardContent className="p-5">
        <form ref={form} onSubmit={submit} className="space-y-8">
          <section className="space-y-4">
            <div>
              <h2 className="text-lg font-semibold">Who runs this installation</h2>
              <p className="text-sm text-muted-foreground">
                Shown on the <AppLink className="underline" href="/policy">policy</AppLink> and <AppLink className="underline" href="/privacy">privacy</AppLink> pages. {PUBLIC_NOTE}
              </p>
            </div>
            <TextField label="Operator" name="operator_name" maxLength={200} hint="A person or organisation, with an address if your law asks for one"
              error={needed(draft.operator_name)} value={draft.operator_name} onChange={operator_name => change({ operator_name })} />
            <TextField label="Contact" name="operator_contact" maxLength={200} hint="For questions, and requests about personal data. For example an e-mail address"
              error={needed(draft.operator_contact)} value={draft.operator_contact} onChange={operator_contact => change({ operator_contact })} />
            <TextField label="Contact for abuse reports (optional)" maxLength={200} value={draft.abuse_contact} onChange={abuse_contact => change({ abuse_contact })} />
            <div className="space-y-1">
              <label htmlFor="purpose" className="text-sm font-medium">Purpose (optional)</label>
              <textarea id="purpose" rows={4} maxLength={2000} aria-describedby="purpose-hint" value={draft.purpose} onChange={e => change({ purpose: e.target.value })}
                className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm" />
              <p id="purpose-hint" className="text-xs text-muted-foreground">What it is used for. Do not name an investigation here</p>
            </div>
          </section>

          <section className="space-y-2">
            <h2 className="text-lg font-semibold">Registration</h2>
            <label className="flex items-start gap-2 text-sm">
              <input type="checkbox" className="mt-1" aria-describedby="registration-hint" checked={draft.registration_open} onChange={e => change({ registration_open: e.target.checked })} />
              People can create an account themselves
            </label>
            <p id="registration-hint" className="text-sm text-muted-foreground">
              Then <strong>everyone who can open this site</strong> can create an account and use it. If this is off, administrators add the users.
            </p>
          </section>

          <section className="space-y-4">
            <h2 className="text-lg font-semibold">What is opened, saved and compared</h2>
            <Switch label="Open onion sites only when the abuse list is loaded" checked={draft.require_blocklist} onChange={require_blocklist => change({ require_blocklist })}>
              Without a list, no onion site is opened. If you switch this off and no list is loaded, <strong>known abuse sites are not blocked</strong>.
              A loaded list is always used. Load it on the <AppLink className="underline" href="/crawler">crawler page</AppLink>.
            </Switch>
            <Switch label="Use the stop terms for scrapes of users too" checked={draft.stop_terms_for_users} onChange={stop_terms_for_users => change({ stop_terms_for_users })}>
              A page with a stop term in its title, description or headings is not saved. The user is told, and the site is not blocked. The crawler
              always uses the terms. They are on its <AppLink className="underline" href="/crawler">page</AppLink>.
            </Switch>
            <Switch label="Allow comparing forum accounts" checked={draft.account_comparison} onChange={account_comparison => change({ account_comparison })}>
              Administrators can then ask the agent <code>@linking</code> whether two forum accounts may belong to one person. That processes personal data:
              check first whether your law allows it. If this is off, the agent refuses. Earlier comparisons stay.
            </Switch>
          </section>

          <section className="space-y-4">
            <div>
              <h2 className="text-lg font-semibold">Limits for each user</h2>
              <p className="text-sm text-muted-foreground">
                These apply to everybody. Under <AppLink className="underline" href="/admin/users">Users</AppLink> you can set other limits for one person.
              </p>
            </div>
            <LimitFields drafts={limits} onChange={drafts => { setLimits(drafts); setMessage(null) }} ceiling={saved.active_scrapes_ceiling} />
          </section>

          <div className="space-y-2">
            {error && <p role="alert" className="text-sm text-danger">{error}</p>}
            <div className="flex flex-wrap items-center gap-3">
              <Button type="submit" aria-disabled={busy}>{busy ? 'Saving…' : 'Save'}</Button>
              <span role="status" className="text-sm">{message ?? (dirty && 'Not saved yet')}</span>
            </div>
          </div>
        </form>
      </CardContent>
    </Card>
  )
}

function Switch({ label, checked, onChange, children }: { label: string; checked: boolean; onChange: (on: boolean) => void; children: ReactNode }) {
  const id = useId()
  return (
    <div className="space-y-1 text-sm">
      <label className="flex items-start gap-2">
        <input type="checkbox" className="mt-1" aria-describedby={id} checked={checked} onChange={e => onChange(e.target.checked)} />
        {label}
      </label>
      <p id={id} className="pl-6 text-muted-foreground">{children}</p>
    </div>
  )
}
