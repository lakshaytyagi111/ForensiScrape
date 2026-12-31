import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { useLoad } from '../hooks/useLoad'
import { getSettings, PUBLIC_NOTE, saveSettings } from '../services/installSettings'
import LoadFailed from './LoadFailed'
import TextField from './TextField'
import { Button } from './ui/button'

/** Asked where it is needed first, so that nothing typed there gets lost on the way to the settings */
export default function OperatorForm({ reason, onSaved, onCancel }: { reason: string; onSaved: () => void; onCancel: () => void }) {
  const { data, error: failure, reload } = useLoad(getSettings)
  const [typed, setTyped] = useState<{ operator_name?: string; operator_contact?: string }>({})
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const heading = useRef<HTMLHeadingElement>(null)
  useEffect(() => heading.current?.focus(), [])

  const name = typed.operator_name ?? data?.operator_name ?? ''
  const contact = typed.operator_contact ?? data?.operator_contact ?? ''
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (busy) return
    setBusy(true)
    setError(null)
    try {
      await saveSettings({ operator_name: name, operator_contact: contact })
      onSaved()
    } catch (err) {
      setError((err as Error).message)
      setBusy(false)
    }
  }

  return (
    <form onSubmit={submit} className="space-y-4">
      <div className="space-y-1 text-sm">
        <h2 ref={heading} tabIndex={-1} className="text-lg font-semibold outline-none">First: who runs this installation?</h2>
        <p>{reason}</p>
        <p className="text-muted-foreground">It appears on the policy and privacy pages. {PUBLIC_NOTE}</p>
      </div>
      {failure !== null && <LoadFailed what="the settings" error={failure} onRetry={reload} />}
      {!data && failure === null && <p className="text-sm text-muted-foreground">Loading…</p>}
      {data && (
        <>
          <TextField label="Operator" required maxLength={200} hint="A person or organisation" value={name} onChange={operator_name => setTyped({ ...typed, operator_name })} />
          <TextField label="Contact" required maxLength={200} hint="For example an e-mail address" value={contact} onChange={operator_contact => setTyped({ ...typed, operator_contact })} />
        </>
      )}
      {error && <p role="alert" className="text-sm text-danger">{error}</p>}
      <div className="flex flex-wrap gap-2">
        {data && <Button type="submit" aria-disabled={busy}>{busy ? 'Saving…' : 'Save and continue'}</Button>}
        <Button type="button" variant="secondary" onClick={onCancel}>Back</Button>
      </div>
    </form>
  )
}
