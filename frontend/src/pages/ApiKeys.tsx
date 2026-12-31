import { useState } from 'react'
import { useLoad } from '../hooks/useLoad'
import api from '../services/api'
import ErrorPage from './ErrorPage'
import { Card, CardContent } from '../components/ui/card'
import { Button } from '../components/ui/button'
import LoadFailed from '../components/LoadFailed'
import {
  KeyRound,
  Copy,
  Check,
  ShieldCheck,
  ShieldOff,
  Clock,
} from 'lucide-react'
import { copyToClipboard } from '../services/utils'

type ApiKey = {
  id: number
  api_key: string
  created_at: string
  expires_at: string | null
  status: 'valid' | 'expired' | 'revoked'
  is_revoked: number
}

const getKeys = async (): Promise<ApiKey[]> => (await api.get('/api/api_keys')).data.api_keys

export default function ApiKeys() {
  const { data: keys, error: failure, reload } = useLoad(getKeys)
  const [message, setMessage] = useState<{ text: string; failed: boolean } | null>(null)
  const [creating, setCreating] = useState(false)
  const [copiedId, setCopiedId] = useState<number | null>(null)

  if (failure !== null && !keys) return <ErrorPage error={failure} />

  async function handleCopy(key: ApiKey) {
    const ok = await copyToClipboard(key.api_key)
    if (ok) {
      setCopiedId(key.id)
      setTimeout(() => setCopiedId(null), 1500)
    }
  }

  async function revokeKey(key: ApiKey) {
    const ok = window.confirm(
      'Are you sure you want to revoke this API key? This action cannot be undone.'
    )
    if (!ok) return

    try {
      await api.del(`/api/api_keys/${key.api_key}`)
      setMessage({ text: 'The key is revoked.', failed: false })
      await reload()
    } catch (err) {
      setMessage({ text: `The key was not revoked. ${(err as Error).message}`, failed: true })
    }
  }

  async function createApiKey() {
    const ok = window.confirm('Generate a new API key? Existing keys will remain active.')
    if (!ok) return

    setCreating(true)
    try {
      await api.post('/api/api-key')
      setMessage({ text: 'Your new key is ready.', failed: false })
      await reload()
    } catch (err) {
      setMessage({ text: `No key was created. ${(err as Error).message}`, failed: true })
    }
    setCreating(false)
  }

  return (
    <div className="px-6 py-6 space-y-6">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
            <h1 className="text-2xl font-semibold">API Keys</h1>
            <p className="text-sm text-muted-foreground mt-1">
            Manage your API credentials and access
            </p>
        </div>

        <Button onClick={createApiKey} disabled={creating}>
            + Create API Key
        </Button>
    </div>

      {message && <p role={message.failed ? 'alert' : 'status'} className={message.failed ? 'text-sm text-danger' : 'text-sm'}>{message.text}</p>}
      {failure !== null && <LoadFailed what="your keys" error={failure} onRetry={reload} />}

      {/* Content */}
      {!keys ? (
        <Card>
          <CardContent className="py-20 flex flex-col items-center text-muted-foreground">
            <KeyRound className="h-8 w-8 mb-3 animate-pulse" />
            Loading API keys…
          </CardContent>
        </Card>
      ) : keys.length === 0 ? (
        <Card>
          <CardContent className="py-20 flex flex-col items-center text-muted-foreground">
            <KeyRound className="h-8 w-8 mb-3 opacity-50" />
            <p className="text-sm">No API keys created yet</p>
            <p className="text-xs mt-1">
              Generate a new key to start using the API
            </p>
          </CardContent>
        </Card>
      ) : (
        <div className="grid gap-4">
          {keys.map(k => {
            const isExpired = k.status === 'expired'
            const isRevoked = Boolean(k.is_revoked)

            return (
              <Card key={k.id} className="hover:bg-muted/40 transition">
                <CardContent className="p-5 space-y-4">
                  {/* Top row */}
                  <div className="flex items-start justify-between gap-4">
                    <div className="min-w-0">
                      <h3 className="font-mono text-sm truncate">
                        {maskKey(k.api_key)}
                      </h3>
                      <p className="text-xs text-muted-foreground mt-1">
                        Created {formatDate(k.created_at)} · Expires{' '}
                        {formatDate(k.expires_at)}
                      </p>
                    </div>

                    <StatusBadge
                      expired={isExpired}
                      revoked={isRevoked}
                    />
                  </div>

                  {/* Actions */}
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="text-xs text-muted-foreground flex items-center gap-1">
                      <Clock className="h-3.5 w-3.5" />
                      {isExpired
                        ? 'This key has expired'
                        : isRevoked
                        ? 'This key is revoked'
                        : 'Active and usable'}
                    </div>

                    <div className="flex gap-2">
                      <Button
                        size="sm"
                        variant="secondary"
                        disabled={isExpired || isRevoked}
                        onClick={() => handleCopy(k)}
                      >
                        {copiedId === k.id ? (
                          <>
                            <Check className="h-4 w-4 mr-1" />
                            Copied
                          </>
                        ) : (
                          <>
                            <Copy className="h-4 w-4 mr-1" />
                            Copy
                          </>
                        )}
                      </Button>

                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => revokeKey(k)}
                        disabled={isRevoked}
                      >
                        Revoke
                      </Button>
                    </div>
                  </div>
                </CardContent>
              </Card>
            )
          })}
        </div>
      )}
    </div>
  )
}

/* ───────────────── helpers ───────────────── */

function maskKey(key: string) {
  if (key.length <= 10) return key
  return `${key.slice(0, 6)}••••••••${key.slice(-4)}`
}

function formatDate(d: string | null) {
  if (!d) return '—'
  try {
    return new Date(d).toLocaleDateString()
  } catch {
    return d
  }
}

function StatusBadge({
  expired,
  revoked,
}: {
  expired: boolean
  revoked: boolean
}) {
  if (revoked) {
    return (
      <span className="inline-flex items-center gap-1 text-xs px-2 py-1 rounded bg-destructive/10 text-danger">
        <ShieldOff className="h-3.5 w-3.5" />
        Revoked
      </span>
    )
  }

  if (expired) {
    return (
      <span className="inline-flex items-center gap-1 text-xs px-2 py-1 rounded bg-muted text-muted-foreground">
        <Clock className="h-3.5 w-3.5" />
        Expired
      </span>
    )
  }

  return (
    <span className="inline-flex items-center gap-1 text-xs px-2 py-1 rounded bg-secondary text-secondary-foreground">
      <ShieldCheck className="h-3.5 w-3.5" />
      Valid
    </span>
  )
}
