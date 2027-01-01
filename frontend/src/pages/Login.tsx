import { useState } from 'react'
import type { FormEvent } from 'react'
import AppLink from '../components/AppLink'
import { useLoad } from '../hooks/useLoad'
import { getAbout } from '../services/about'
import api from '../services/api'
import { Card, CardContent, CardDescription, CardHeader } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Button } from '@/components/ui/button'
import { LogIn } from 'lucide-react'

/** Set in the history by the page that led here */
const NOTICES: Record<string, string> = {
  created: 'Account created. Log in to continue.',
  password: 'Password saved. Log in to continue.',
  ended: 'You have been logged out. Log in to continue.',
}

export default function Login({ onLogin }: { onLogin: () => void }){
  const [from] = useState(() => (window.history.state ?? {}) as { notice?: string; username?: string })
  const [username,setUsername] = useState(from.username ?? '')
  const [password,setPassword] = useState('')
  const [msg,setMsg] = useState<string| null>(null)
  const { data: about } = useLoad(getAbout)
  const [loading,setLoading] = useState(false)

  async function submit(e:FormEvent){
    e.preventDefault()
    setLoading(true)
    setMsg(null)
    try{
      await api.post('/api/login', { username, password })
      onLogin()
    }catch(err){
      setMsg((err as Error).message)
    }finally{
      setLoading(false)
    }
  }

  return (
    <div className="flex items-center justify-center min-h-[calc(100vh-200px)]">
      <Card className="w-full max-w-md">
        <CardHeader className="space-y-1">
          <div className="flex items-center gap-2">
            <LogIn className="w-5 h-5" />
            <h1 className="text-2xl font-semibold leading-none tracking-tight">Log in</h1>
          </div>
          <CardDescription>Saved web pages, mainly onion sites, for authorised research.</CardDescription>
        </CardHeader>
        <CardContent>
          {from.notice && !msg && <p role="status" className="mb-4 text-sm">{NOTICES[from.notice]}</p>}
          {msg && <p role="alert" className="mb-4 text-sm text-danger">{msg}</p>}
          <form onSubmit={submit} className="space-y-4">
            <div className="space-y-2">
              <label htmlFor="username" className="text-sm font-medium">Username</label>
              <Input id="username" required autoComplete="username" value={username} onChange={e=>setUsername(e.target.value)} placeholder="Enter username" />
            </div>
            <div className="space-y-2">
              <label htmlFor="password" className="text-sm font-medium">Password</label>
              <Input id="password" required autoComplete="current-password" value={password} onChange={e=>setPassword(e.target.value)} placeholder="Enter password" type="password" />
            </div>
            <Button className="w-full" type="submit" disabled={loading}>
              {loading ? 'Logging in…' : 'Log in'}
            </Button>
          </form>
          <div className="mt-4 text-center text-sm text-muted-foreground">
            {about?.registration_open && (
              <>
                Don't have an account?{' '}
                {/* Keeps the page to return to */}
                <AppLink href={`/register${window.location.search}`} className="text-link hover:underline">Create account</AppLink>
              </>
            )}
            {about && !about.registration_open && 'No account, or password forgotten? Ask an administrator of this installation.'}
            {about && (about.operator_name || about.operator_contact) && (
              <p className="mt-3">
                {about.operator_name && `Run by ${about.operator_name}. `}{about.operator_contact && `Contact: ${about.operator_contact}`}
              </p>
            )}
          </div>
        </CardContent>
      </Card>
    </div>
  )
}
