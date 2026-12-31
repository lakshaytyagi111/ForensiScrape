import { useId } from 'react'
import { LIMIT_NAMES, LIMITS, valueText } from '../services/limits'
import type { LimitDraft, LimitDrafts, LimitName, LimitValue } from '../services/limits'
import { Input } from './ui/input'

type Props = {
  drafts: LimitDrafts
  onChange: (drafts: LimitDrafts) => void
  /** Only for one user: what "Default" means at present. null if it could not be loaded */
  defaults?: Record<LimitName, LimitValue> | null
  /** What the server allows for scrapes at the same time, if known */
  ceiling?: number
}

export default function LimitFields({ drafts, onChange, defaults, ceiling }: Props) {
  return (
    <div className="space-y-4">
      <div className="grid gap-4 sm:grid-cols-2">
        {LIMIT_NAMES.map(name => (
          <Field key={name} name={name} draft={drafts[name]} onChange={draft => onChange({ ...drafts, [name]: draft })}
            standard={defaults === undefined ? undefined : defaults ? `Default (${valueText(defaults[name])})` : 'Default'}
            ceiling={name === 'active_scrapes' ? ceiling : undefined} />
        ))}
      </div>
      <ul className="list-disc space-y-1 pl-5 text-xs text-muted-foreground">
        <li>“None allowed” refuses every new scrape, or every question.</li>
        <li>
          {LIMITS.active_scrapes.label}: never more than {ceiling ?? 'the server allows'}, also if a higher number or “unlimited” is chosen.
          Only the operator of the server can raise this.
        </li>
        <li>Administrators have limits too, but can change their own at any time.</li>
        <li>A lower limit stops nothing that already waits or runs. It only refuses new work.</li>
      </ul>
    </div>
  )
}

type FieldProps = { name: LimitName; draft: LimitDraft; onChange: (draft: LimitDraft) => void; standard?: string; ceiling?: number }

function Field({ name, draft, onChange, standard, ceiling }: FieldProps) {
  const id = useId()
  const { label, max } = LIMITS[name]
  return (
    <div className="space-y-1">
      <label htmlFor={id} className="text-sm font-medium">{label}</label>
      <div className="flex gap-2">
        <select id={id} value={draft.choice} onChange={e => onChange({ ...draft, choice: e.target.value as LimitDraft['choice'] })}
          className="h-9 min-w-0 flex-1 rounded-md border border-input bg-background px-3 text-sm">
          {standard && <option value="default">{standard}</option>}
          <option value="number">A number</option>
          <option value="unlimited">Unlimited{ceiling !== undefined && ` (at most ${ceiling})`}</option>
          <option value="none">None allowed</option>
        </select>
        {draft.choice === 'number' && (
          <Input type="number" required min={1} max={max} step={1} className="w-28" aria-label={`${label}, number`}
            value={draft.text} onChange={e => onChange({ ...draft, text: e.target.value })} />
        )}
      </div>
    </div>
  )
}
