import { useEffect, useState } from 'react'
import api, { ApiError } from '../services/api'
import ErrorPage from './ErrorPage'
import { isValidEmail } from '../services/utils'
import { Card, CardContent } from '../components/ui/card'
import { Button } from '../components/ui/button'
import { Input } from '../components/ui/input'
import ChangePassword from '../components/ChangePassword'
import LimitUsage from '../components/LimitUsage'
import TextField from '../components/TextField'
import { LIMIT_NAMES } from '../services/limits'
import {
  User,
  Mail,
  KeyRound,
  Eye,
  EyeOff,
  type LucideIcon,
} from 'lucide-react'

type UserProfile = {
  username: string
  email: string | null
  geminiApiKey?: { key_preview?: string } | null
}

export default function Profile() {
  const [user, setUser] = useState<UserProfile | null>(null)
  const [editing, setEditing] = useState(false)
  const [showKey, setShowKey] = useState(false)
  const [failure, setFailure] = useState<unknown>(null)
  const [msg, setMsg] = useState<string | null>(null)

  const [form, setForm] = useState({
    username: '',
    email: '',
    apikey: '',
  })

  const [errors, setErrors] = useState<Record<string, string>>({})

  useEffect(() => {
    api
      .get('/api/profile')
      .then(r => {
        const d = r?.data || r
        setUser(d)
        setForm({
          username: d?.username || '',
          email: d?.email || '',
          apikey: '',
        })
      })
      .catch(setFailure)
  }, [])

  if (failure) return <ErrorPage error={failure} />

  function startEdit() {
    setEditing(true)
    setErrors({})
    setMsg(null)
  }

  function cancelEdit() {
    if (!user) return
    setEditing(false)
    setErrors({})
    setMsg(null)
    setShowKey(false)
    setForm({
      username: user.username,
      email: user.email || '',
      apikey: '',
    })
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault()

    const errs: Record<string, string> = {}
    if (!form.username.trim()) errs.username = 'Username is required'
    if (form.email && !isValidEmail(form.email))
      errs.email = 'Invalid email address'

    if (Object.keys(errs).length) {
      setErrors(errs)
      return
    }

    try {
      await api.put('/api/profile', {
        username: form.username,
        email: form.email,
        apikey: form.apikey,
      })

      setMsg('Profile updated successfully')
      setEditing(false)
      setShowKey(false)
      setForm(f => ({ ...f, apikey: '' }))

      const fresh = await api.get('/api/profile')
      setUser(fresh?.data || fresh)
    } catch (err) {
      const data = err instanceof ApiError ? err.data : null
      setErrors(data?.errors && !Array.isArray(data.errors) ? data.errors : {})
      setMsg(data?.error || (data?.errors ? 'Please correct the marked fields' : (err as Error).message))
    }
  }

  /* ───────────────── Render ───────────────── */

  return (
    <div className="px-6 py-6 max-w-3xl space-y-6">
      {/* Header */}
      <div>
        <h1 className="text-2xl font-semibold">Profile</h1>
        <p className="text-sm text-muted-foreground mt-1">
          Your name, password and limits
        </p>
      </div>

      {!user ? (
        <Card>
          <CardContent className="py-20 text-center text-muted-foreground">
            Loading profile…
          </CardContent>
        </Card>
      ) : (
        <Card>
          <CardContent className="p-6 space-y-6">
            {msg && <p role="status" className="text-sm">{msg}</p>}

            {/* View mode */}
            {!editing && (
              <div className="space-y-4">
                <InfoRow
                  icon={User}
                  label="Username"
                  value={user.username}
                />
                <InfoRow
                  icon={Mail}
                  label="Email"
                  value={user.email || '—'}
                />
                <InfoRow
                  icon={KeyRound}
                  label="Gemini API Key"
                  value={user.geminiApiKey?.key_preview || '—'}
                  mono
                />

                <Button onClick={startEdit}>
                  Edit Profile
                </Button>
              </div>
            )}

            {/* Edit mode */}
            {editing && (
              <form
                onSubmit={submit}
                className="space-y-5"
              >
                <TextField
                  label="Username"
                  autoComplete="username"
                  value={form.username}
                  error={errors.username}
                  onChange={v =>
                    setForm({ ...form, username: v })
                  }
                />

                <TextField
                  label="Email (optional)"
                  autoComplete="email"
                  value={form.email}
                  error={errors.email}
                  onChange={v =>
                    setForm({ ...form, email: v })
                  }
                />

                {/* Gemini API Key */}
                <div className="space-y-1">
                  <label className="text-sm font-medium">
                    Gemini API Key
                  </label>
                  <div className="flex gap-2">
                    <Input
                      type={showKey ? 'text' : 'password'}
                      value={form.apikey}
                      autoComplete="off"
                      placeholder={
                        user.geminiApiKey?.key_preview
                          ? 'Leave blank to keep your saved key'
                          : 'Enter your Gemini API key'
                      }
                      onChange={e =>
                        setForm({
                          ...form,
                          apikey: e.target.value,
                        })
                      }
                      className="font-mono"
                    />

                    <Button
                      type="button"
                      variant="ghost"
                      onClick={() =>
                        setShowKey(v => !v)
                      }
                    >
                      {showKey ? (
                        <EyeOff className="h-4 w-4" />
                      ) : (
                        <Eye className="h-4 w-4" />
                      )}
                    </Button>
                  </div>
                  {errors.apikey && (
                    <p className="text-xs text-danger">
                      {errors.apikey}
                    </p>
                  )}
                </div>

                {/* Actions */}
                <div className="flex gap-2">
                  <Button type="submit">
                    Save Changes
                  </Button>
                  <Button
                    type="button"
                    variant="ghost"
                    onClick={cancelEdit}
                  >
                    Cancel
                  </Button>
                </div>
              </form>
            )}
          </CardContent>
        </Card>
      )}

      {user && (
        <Card>
          <CardContent className="space-y-3 p-6">
            <h2 className="text-lg font-semibold">Your limits</h2>
            <LimitUsage names={LIMIT_NAMES} />
            <p className="text-xs text-muted-foreground">Administrators set them.</p>
          </CardContent>
        </Card>
      )}
      {user && <ChangePassword username={user.username} />}
    </div>
  )
}

/* ───────────────── Components ───────────────── */

function InfoRow({
  icon: Icon,
  label,
  value,
  mono,
}: {
  icon: LucideIcon
  label: string
  value: string
  mono?: boolean
}) {
  return (
    <div className="flex items-start gap-3">
      <Icon className="h-4 w-4 text-muted-foreground mt-1" />
      <div>
        <p className="text-xs text-muted-foreground">
          {label}
        </p>
        <p
          className={`text-sm ${
            mono ? 'font-mono' : ''
          }`}
        >
          {value}
        </p>
      </div>
    </div>
  )
}
