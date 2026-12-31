import { useState } from 'react'
import type { FormEvent } from 'react'
import { useLoad } from '../hooks/useLoad'
import { getAbout } from '../services/about'
import api, { ApiError } from '../services/api'
import { Card, CardContent, CardDescription, CardHeader } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Button } from '@/components/ui/button'
import { UserPlus } from 'lucide-react'
import AppLink from '../components/AppLink'
import LoadFailed from '../components/LoadFailed'

export default function Register(){
  const [username,setUsername] = useState('')
  const [email,setEmail] = useState('')
  const [password,setPassword] = useState('')
  const [confirm,setConfirm] = useState('')
  const [errors,setErrors] = useState<string[]>([])
  const [loading,setLoading] = useState(false)
  const { data: about, error: failure, reload } = useLoad(getAbout)

  async function submit(e:FormEvent){
    e.preventDefault()
    setLoading(true)
    setErrors([])
    try{
      await api.post('/api/register',{username,email,password,confirm_password:confirm})
      window.history.pushState({ notice: 'created', username }, '', `/login${window.location.search}`)
      window.dispatchEvent(new PopStateEvent('popstate'))
    }catch(err){
      if (err instanceof ApiError && err.code === 'registration_closed') await reload() // closed while this was filled in
      setErrors(err instanceof ApiError ? err.reasons : [(err as Error).message])
    }finally{
      setLoading(false)
    }
  }

  if (failure !== null) return <LoadFailed what="whether you can register here" error={failure} onRetry={reload} />
  if (!about) return <p className="text-sm text-muted-foreground">Loading…</p>
  if (!about.registration_open) {
    return (
      <div className="mx-auto max-w-md space-y-3 py-12 text-sm">
        <h1 className="text-2xl font-semibold">Registration is closed</h1>
        <p>An administrator of this installation has to add you. You then get a link to choose your password.</p>
        {about.operator_name && <p>It is run by {about.operator_name}.</p>}
        {about.operator_contact && <p>Contact: {about.operator_contact}</p>}
        <p><AppLink href="/login" className="text-link hover:underline">Go to login</AppLink></p>
      </div>
    )
  }

  return (
    <div className="flex items-center justify-center min-h-[calc(100vh-200px)]">
      <Card className="w-full max-w-md">
        <CardHeader className="space-y-1">
          <div className="flex items-center gap-2">
            <UserPlus className="w-5 h-5" />
            <h1 className="text-2xl font-semibold leading-none tracking-tight">Create account</h1>
          </div>
          <CardDescription>Save and compare web pages through Tor</CardDescription>
        </CardHeader>
        <CardContent>
          {errors.length > 0 && <ul role="alert" className="mb-4 space-y-1 text-sm text-danger">{errors.map(e => <li key={e}>{e}</li>)}</ul>}
          <form onSubmit={submit} className="space-y-4">
            <div className="space-y-2">
              <label htmlFor="username" className="text-sm font-medium">Username</label>
              <Input id="username" required autoComplete="username" value={username} onChange={e=>setUsername(e.target.value)} placeholder="Choose username" />
            </div>
            <div className="space-y-2">
              <label htmlFor="email" className="text-sm font-medium">Email (optional)</label>
              <Input id="email" autoComplete="email" value={email} onChange={e=>setEmail(e.target.value)} placeholder="Enter email" type="email" />
            </div>
            <div className="space-y-2">
              <label htmlFor="password" className="text-sm font-medium">Password</label>
              <Input id="password" required autoComplete="new-password" value={password} onChange={e=>setPassword(e.target.value)} placeholder="Create password" type="password" />
            </div>
            <div className="space-y-2">
              <label htmlFor="confirm" className="text-sm font-medium">Confirm Password</label>
              <Input id="confirm" required autoComplete="new-password" value={confirm} onChange={e=>setConfirm(e.target.value)} placeholder="Confirm password" type="password" />
            </div>
            <p className="text-xs text-muted-foreground">
              Please read the <AppLink className="underline" href="/policy">acceptable use policy</AppLink> and
              the <AppLink className="underline" href="/privacy">privacy page</AppLink> first.
            </p>
            <Button className="w-full" type="submit" disabled={loading}>
              {loading ? 'Creating account...' : 'Create account'}
            </Button>
          </form>
          <div className="mt-4 text-center text-sm text-muted-foreground">
            Already have an account?{' '}
            <AppLink href={`/login${window.location.search}`} className="text-link hover:underline">Sign in</AppLink>
          </div>
        </CardContent>
      </Card>
    </div>
  )
}
