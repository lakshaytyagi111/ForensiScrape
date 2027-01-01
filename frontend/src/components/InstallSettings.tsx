import { useEffect, useId, useRef, useState } from 'react'
import type { FormEvent, ReactNode } from 'react'
import { useLoad } from '../hooks/useLoad'
import ErrorPage from '../pages/ErrorPage'
import { ApiError } from '../services/api'
import { changesOf, getSettings, PUBLIC_NOTE, saveSettings, shorterPeriod } from '../services/installSettings'
import type { Settings, Shorter, WhoMay } from '../services/installSettings'
import { draftsOf, valuesOf } from '../services/limits'
import type { LimitName, LimitValue } from '../services/limits'
import { pagesText } from '../services/removedPages'
import { askBeforeLeaving } from '../services/unsaved'
import AppLink from './AppLink'
import ConfirmDialog from './ConfirmDialog'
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

/** An empty field switches it off */
const days = (text: string) => (text.trim() ? Number(text) : null)
const entries = (n: number) => (n === 1 ? '1 entry' : `${n.toLocaleString()} entries`)

function Form({ initial }: { initial: Settings }) {
  const [openedAt] = useState(() => Date.now())
  const [saved, setSaved] = useState(initial)
  const [draft, setDraft] = useState(initial)
  const [limits, setLimits] = useState(() => draftsOf(initial))
  const [message, setMessage] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [missing, setMissing] = useState(false)
  const [busy, setBusy] = useState(false)
  /** The changes that were refused, and what they delete. Exactly these are sent again */
  const [shorter, setShorter] = useState<{ changes: Partial<Settings>; deletes: Shorter } | null>(null)
  const form = useRef<HTMLFormElement>(null)
  const changes = changesOf(saved, { ...draft, ...(valuesOf(limits) as Record<LimitName, LimitValue>) }) // nobody can choose "default" here
  const dirty = Object.keys(changes).length > 0
  useEffect(() => (dirty ? askBeforeLeaving('Leave without saving the settings?') : undefined), [dirty])

  const change = (part: Partial<Settings>) => {
    setDraft({ ...draft, ...part })
    setMessage(null)
  }

  const show = (now: Settings) => {
    setSaved(now)
    setDraft(now)
    setLimits(draftsOf(now))
    setMessage('Saved')
  }

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (busy) return
    setError(null)
    setMissing(false)
    if (!dirty) return setMessage('Nothing has changed')
    setBusy(true)
    try {
      show(await saveSettings(changes))
    } catch (err) {
      const deletes = shorterPeriod(err)
      if (deletes) return setShorter({ changes, deletes })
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
              A loaded list is always used. Load it on the <AppLink className="underline" href="/admin/crawler">crawler page</AppLink>.
            </Switch>
            <Switch label="Use the stop terms for scrapes of users too" checked={draft.stop_terms_for_users} onChange={stop_terms_for_users => change({ stop_terms_for_users })}>
              A page with a stop term in its title, description or headings is not saved. The user is told, and the site is not blocked. The crawler
              always uses the terms. They are on its <AppLink className="underline" href="/admin/crawler">page</AppLink>.
            </Switch>
            <Switch label="Allow comparing forum accounts" checked={draft.account_comparison} onChange={account_comparison => change({ account_comparison })}>
              Administrators can then ask the agent <code>@linking</code> whether two forum accounts may belong to one person. That processes personal data:
              check first whether your law allows it. If this is off, the agent refuses. Earlier comparisons stay.
            </Switch>
          </section>

          <section className="space-y-4">
            <div>
              <h2 className="text-lg font-semibold">Scrape and crawl from the chat</h2>
              <p className="text-sm text-muted-foreground">
                Nothing starts before the user confirms the address. Every crawl a user asks for also waits for your approval,
                under <AppLink className="underline" href="/admin/crawler/requests">Requests of users</AppLink>. This works while the agents are off too.
              </p>
            </div>
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <Who label="Who may scrape from the chat" value={draft.chat_scrape} onChange={chat_scrape => change({ chat_scrape })} />
              <Who label="Who may ask for a crawl" value={draft.chat_crawl} onChange={chat_crawl => change({ chat_crawl })} />
              <TextField label="Most pages in a crawl request of a user" type="number" required min={1} max={10000} step={1} hint="Administrators are not bound by this"
                value={Number.isNaN(draft.chat_crawl_pages) ? '' : draft.chat_crawl_pages} onChange={text => change({ chat_crawl_pages: text.trim() ? Number(text) : NaN })} />
            </div>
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

          <section className="space-y-4">
            <div>
              <h2 className="text-lg font-semibold">Delete old data automatically</h2>
              <p className="text-sm text-muted-foreground">
                Off while a field is empty. What is deleted cannot be brought back, except from your backups, which the app does not touch. The{' '}
                <AppLink className="underline" href="/privacy">privacy page</AppLink> shows both numbers.
              </p>
            </div>
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <TextField label="Keep the request log (days)" type="number" min={7} max={3650} step={1} value={draft.keep_logs_days ?? ''}
                hint="7 to 3650. Empty: for ever. Who opened what, with the IP address. The admin log is always kept" onChange={text => change({ keep_logs_days: days(text) })} />
              <TextField label="Keep saved pages (days)" type="number" min={30} max={36500} step={1} value={draft.keep_pages_days ?? ''}
                hint="30 to 36500. Empty: for ever. Pages in a case and hidden pages always stay" onChange={text => change({ keep_pages_days: days(text) })} />
            </div>
            {saved.keep_pages_from !== null && (
              <p className="text-sm">
                Saved pages older than {saved.keep_pages_days} days are deleted {saved.keep_pages_from * 1000 > openedAt ? 'from' : 'since'} {new Date(saved.keep_pages_from * 1000).toLocaleString()}.
              </p>
            )}
          </section>

          <div className="space-y-2">
            {error && <p role="alert" className="text-sm text-danger">{error}</p>}
            <div className="flex flex-wrap items-center gap-3">
              <Button type="submit" aria-disabled={busy}>{busy ? 'Saving…' : 'Save'}</Button>
              <span role="status" className="text-sm">{message ?? (dirty && 'Not saved yet')}</span>
            </div>
          </div>
        </form>
        {shorter && (
          <ConfirmDialog title="Delete old data for good?" action="Save and delete" busyText="Saving…" destructive onClose={() => setShorter(null)}
            onConfirm={async () => {
              const now = await saveSettings({ ...shorter.changes, confirm_retention: true })
              setShorter(null)
              show(now)
            }}>
            <p className="rounded-md border-2 border-red-700 p-3 font-bold dark:border-red-400">This cannot be undone. In some countries you must preserve such data. Nothing has been saved yet.</p>
            {shorter.deletes.logs !== null && (
              <p>Request log: entries older than {shorter.changes.keep_logs_days} days are deleted, from now on and always. Now that is {entries(shorter.deletes.logs)}. It starts at once.</p>
            )}
            {shorter.deletes.pages !== null && (
              <p>
                Saved pages of all users: those older than {shorter.changes.keep_pages_days} days are deleted, from now on and always, with everything found in them.
                Now that is {pagesText(shorter.deletes.pages)}. It starts in 7 days. Until then, all users see a message and can put pages they need into a case.
              </p>
            )}
          </ConfirmDialog>
        )}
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

function Who({ label, value, onChange }: { label: string; value: WhoMay; onChange: (value: WhoMay) => void }) {
  const id = useId()
  return (
    <div className="space-y-1">
      <label htmlFor={id} className="text-sm font-medium">{label}</label>
      <select id={id} value={value} onChange={e => onChange(e.target.value as WhoMay)} className="h-9 w-full rounded-md border border-input bg-background px-3 text-sm">
        <option value="off">Nobody</option>
        <option value="admins">Administrators only</option>
        <option value="everyone">Everyone</option>
      </select>
    </div>
  )
}
