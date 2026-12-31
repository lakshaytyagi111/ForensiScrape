import { useState } from 'react'
import type { FormEvent } from 'react'
import api, { ApiError } from '../services/api'
import TextField from './TextField'
import { Button } from './ui/button'
import { Card, CardContent } from './ui/card'

const EMPTY = { current: '', next: '', confirm: '' }

export default function ChangePassword({ username }: { username: string }) {
  const [form, setForm] = useState(EMPTY)
  const [errors, setErrors] = useState<string[]>([])
  const [done, setDone] = useState(false)
  const [busy, setBusy] = useState(false)
  const change = (part: Partial<typeof EMPTY>) => {
    setForm({ ...form, ...part })
    setDone(false)
  }

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (busy) return
    setBusy(true)
    setErrors([])
    setDone(false)
    try {
      await api.post('/api/change_password', { current_password: form.current, new_password: form.next, confirm_password: form.confirm })
      setForm(EMPTY)
      setDone(true)
    } catch (err) {
      setErrors((err as ApiError).reasons)
      // The account was changed by an administrator: this session has ended, and any request shows it
      if ((err as ApiError).status === 409) api.get('/api/profile').catch(() => {})
    } finally {
      setBusy(false)
    }
  }

  return (
    <Card>
      <CardContent className="p-6">
        <form onSubmit={submit} className="space-y-4">
          <div>
            <h2 className="text-lg font-semibold">Change password</h2>
            <p className="text-sm text-muted-foreground">This logs you out everywhere else.</p>
          </div>
          {/* For password managers */}
          <input type="text" autoComplete="username" value={username} readOnly hidden />
          <TextField label="Current password" type="password" required autoComplete="current-password" value={form.current} onChange={current => change({ current })} />
          <TextField label="New password" type="password" required autoComplete="new-password" hint="At least 8 characters" value={form.next} onChange={next => change({ next })} />
          <TextField label="Repeat the new password" type="password" required autoComplete="new-password" value={form.confirm} onChange={confirm => change({ confirm })} />
          {errors.length > 0 && <ul role="alert" className="text-sm text-danger">{errors.map(e => <li key={e}>{e}</li>)}</ul>}
          <Button type="submit" aria-disabled={busy}>{busy ? 'Saving…' : 'Change password'}</Button>
          <p role="status" className="text-sm">{done && 'Password changed. Your other sessions have ended.'}</p>
        </form>
      </CardContent>
    </Card>
  )
}
