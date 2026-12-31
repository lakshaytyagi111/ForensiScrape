import { useState } from 'react'
import type { FormEvent } from 'react'
import type { Account } from '../services/accounts'
import type { Settings } from '../services/installSettings'
import { saveOwnLimits, usageText } from '../services/limits'
import type { LimitDrafts, OwnLimits } from '../services/limits'
import LimitFields from './LimitFields'
import { Button } from './ui/button'

type Props = {
  user: Account
  drafts: LimitDrafts
  onChange: (drafts: LimitDrafts) => void
  /** What differs from the saved limits */
  changes: Partial<OwnLimits>
  settings: Settings | null
  onSaved: () => void
  onCancel: () => void
}

/** The limits of one user. What is typed is kept by the page, because a search in the list removes this form */
export default function UserLimits({ user, drafts, onChange, changes, settings, onSaved, onCancel }: Props) {
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (busy) return
    if (Object.keys(changes).length === 0) return onCancel()
    setBusy(true)
    setError(null)
    try {
      await saveOwnLimits(user.id, changes)
      onSaved()
    } catch (err) {
      setError((err as Error).message)
      setBusy(false)
    }
  }

  return (
    <form onSubmit={submit} aria-label={`Limits of ${user.username}`} className="space-y-4 rounded-md border p-4">
      <p className="text-xs text-muted-foreground">Now: {user.limits.map(limit => usageText(limit)).join(' · ')}</p>
      <LimitFields drafts={drafts} onChange={onChange} defaults={settings} ceiling={settings?.active_scrapes_ceiling} />
      {error && <p role="alert" className="text-sm text-danger">{error}</p>}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" size="sm" aria-disabled={busy}>{busy ? 'Saving…' : 'Save limits'}</Button>
        <Button type="button" size="sm" variant="secondary" onClick={onCancel}>Cancel</Button>
      </div>
    </form>
  )
}
