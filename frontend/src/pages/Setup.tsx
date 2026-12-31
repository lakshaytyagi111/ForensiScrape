import { useCallback, useEffect, useState } from 'react'
import type { FormEvent, ReactNode } from 'react'
import AppLink from '../components/AppLink'
import LoadFailed from '../components/LoadFailed'
import TextField from '../components/TextField'
import { Button } from '../components/ui/button'
import { Card, CardContent } from '../components/ui/card'
import { useLoad } from '../hooks/useLoad'
import api, { ApiError } from '../services/api'
import { forgetToken, takeToken } from '../services/setupToken'
import type { UserInfo } from '../services/types'

type Props = { user: UserInfo | null; onLoggedOut: () => void }

/** Opened with a one-time link: the first password, or a new one */
export default function Setup(props: Props) {
  const [token, setToken] = useState(takeToken)

  useEffect(() => {
    // Another link opened in this tab changes only the part behind #, which does not load the page again
    const follow = () => setToken(takeToken())
    window.addEventListener('hashchange', follow)
    return () => window.removeEventListener('hashchange', follow)
  }, [])

  return (
    <div className="mx-auto max-w-md py-6">
      <Card>
        <CardContent className="space-y-4 p-6 text-sm">
          <h1 className="text-2xl font-semibold">Choose a password</h1>
          {token ? <Choose key={token} token={token} {...props} /> : (
            <Problem>Open the setup link you were given again. To keep it safe, this page does not remember it after a reload.{' '}
              No link any more? Ask the person who gave it to you. If you installed the app yourself, start it again: it shows a new link while
              nobody has a password.</Problem>
          )}
        </CardContent>
      </Card>
    </div>
  )
}

function Problem({ children }: { children: ReactNode }) {
  return (
    <>
      <p role="alert">{children}</p>
      <p>Did you choose a password already? <AppLink href="/login" className="text-link hover:underline">Go to login</AppLink></p>
    </>
  )
}

function Choose({ token, user, onLoggedOut }: Props & { token: string }) {
  const check = useCallback(async (): Promise<{ username: string }> => (await api.post('/api/setup/check', { token })).data, [token])
  const { data: account, error: failure, reload } = useLoad(check)
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [loggedIn, setLoggedIn] = useState<string | null>(null) // the server's text, if another tab logged in
  const [busy, setBusy] = useState(false)

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (busy) return
    setBusy(true)
    setError(null)
    try {
      await api.post('/api/setup', { token, password, confirm_password: confirm })
      forgetToken()
      window.history.replaceState({ notice: 'password', username: account?.username }, '', '/login') // Back must not lead to a used link
      window.dispatchEvent(new PopStateEvent('popstate'))
    } catch (err) {
      const refused = err as ApiError
      if (refused.code === 'logged_in') setLoggedIn(refused.message)
      else if (refused.status === 404) await reload() // used, replaced or expired in the meantime
      else setError(refused.message)
      setBusy(false)
    }
  }

  const logout = async () => {
    setError(null)
    try {
      await api.get('/api/logout')
      setLoggedIn(null)
      onLoggedOut()
    } catch (err) {
      setError(`You are still logged in. ${(err as Error).message}`)
    }
  }

  if (failure instanceof ApiError && failure.status === 404) return <Problem>{failure.message}</Problem>
  if (failure !== null) return <LoadFailed what="the setup link" error={failure} onRetry={reload} />
  if (!account) return <p className="text-muted-foreground">Checking the link…</p>

  if (user || loggedIn) {
    return (
      <>
        <p>{user ? `You are logged in as ${user.username}.` : loggedIn} This link is for the account <strong>{account.username}</strong>.</p>
        <p>Log out to use it. Nothing changes until you save a password.</p>
        {error && <p role="alert" className="text-danger">{error}</p>}
        <div className="flex flex-wrap gap-2">
          <Button onClick={logout}>Log out and continue</Button>
          {user && <Button variant="secondary" asChild><AppLink href="/dashboard">Stay logged in</AppLink></Button>}
        </div>
      </>
    )
  }
  return (
    <form onSubmit={submit} className="space-y-4">
      <TextField label="Username" autoComplete="username" readOnly value={account.username} hint="You log in with this name" />
      <TextField label="Password" type="password" required autoComplete="new-password" hint="At least 8 characters" value={password} onChange={setPassword} />
      <TextField label="Repeat the password" type="password" required autoComplete="new-password" value={confirm} onChange={setConfirm} />
      {error && <p role="alert" className="text-danger">{error}</p>}
      <p className="text-xs text-muted-foreground">
        Please read the <a className="underline" href="/policy" target="_blank" rel="noopener">acceptable use policy</a> and
        the <a className="underline" href="/privacy" target="_blank" rel="noopener">privacy page</a> first. Both open in a new tab.
      </p>
      <Button type="submit" className="w-full" aria-disabled={busy}>{busy ? 'Saving…' : 'Save password'}</Button>
    </form>
  )
}
