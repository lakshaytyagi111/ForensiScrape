import { useId } from 'react'
import type { ComponentProps } from 'react'
import { Input } from './ui/input'

type Props = Omit<ComponentProps<'input'>, 'id' | 'onChange'> & {
  label: string
  hint?: string
  error?: string
  onChange?: (value: string) => void
}

export default function TextField({ label, hint, error, onChange, ...rest }: Props) {
  const id = useId()
  const notes = [hint && `${id}h`, error && `${id}e`].filter(Boolean).join(' ')
  return (
    <div className="space-y-1">
      <label htmlFor={id} className="text-sm font-medium">{label}</label>
      <Input {...rest} id={id} aria-invalid={error ? true : undefined} aria-describedby={notes || undefined} onChange={e => onChange?.(e.target.value)} />
      {hint && <p id={`${id}h`} className="text-xs text-muted-foreground">{hint}</p>}
      {error && <p id={`${id}e`} className="text-xs text-danger">{error}</p>}
    </div>
  )
}
