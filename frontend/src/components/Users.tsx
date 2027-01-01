import { useEffect, useRef, useState } from 'react'
import type { FormEvent, ReactNode } from 'react'
import { useLoad } from '../hooks/useLoad'
import ErrorPage from '../pages/ErrorPage'
import { isThisComputer, loginState, QUESTIONS, ROLES } from '../services/accounts'
import type { Account } from '../services/accounts'
import api, { ApiError } from '../services/api'
import { changesOf, getSettings } from '../services/installSettings'
import { draftsOf, LIMITS, ownOf, valuesOf, valueText } from '../services/limits'
import type { LimitDrafts, OwnLimits } from '../services/limits'
import { deleteUser, type UserDeletion } from '../services/deleteUser'
import { askBeforeLeaving } from '../services/unsaved'
import AppLink from './AppLink'
import DeleteUser from './DeleteUser'
import LoadFailed from './LoadFailed'
import LongList from './LongList'
import OperatorForm from './OperatorForm'
import SetupLinkCard from './SetupLinkCard'
import type { NewLink } from './SetupLinkCard'
import { Button } from './ui/button'
import { Card, CardContent } from './ui/card'
import { Input } from './ui/input'
import TextField from './TextField'
import UserLimits from './UserLimits'

const getUsers = async (): Promise<Account[]> => (await api.get('/api/admin/users')).data
const day = (seconds: number) => new Date(seconds * 1000).toLocaleDateString()
const time = (seconds: number) => new Date(seconds * 1000).toLocaleString()

export default function Users({ self }: { self: number }) {
  const { data: users, error: failure, reload } = useLoad(getUsers)
  const settings = useLoad(getSettings) // only for what "Default" means. Without it the limits still work
  const [editing, setEditing] = useState<{ id: number; saved: OwnLimits; drafts: LimitDrafts } | null>(null)
  const [links, setLinks] = useState<NewLink[]>([])
  const [search, setSearch] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [message, setMessage] = useState('')
  const [heldCases, setHeldCases] = useState(false) // the error is about cases on hold
  const [deleting, setDeleting] = useState<{ id: number; first: UserDeletion } | null>(null)
  const busy = useRef(false)
  const heading = useRef<HTMLHeadingElement>(null)
  const list = useRef<HTMLDivElement>(null)

  const changes = editing ? changesOf(editing.saved, valuesOf(editing.drafts)) : {}
  const dirty = Object.keys(changes).length > 0
  const names = links.map(link => link.username).join(', ')
  // One question for both: only one can be registered at a time
  const question = names
    ? `Leave this page? The setup link for ${names} is not shown again.${dirty ? ' The changed limits are not saved either.' : ''}`
    : dirty ? 'Leave without saving the limits?' : null
  useEffect(() => (question ? askBeforeLeaving(question) : undefined), [question])

  // A deleted user disappears by itself
  const waiting = users?.some(user => user.deleting) ?? false
  useEffect(() => {
    if (!waiting) return
    const timer = setInterval(reload, 5000)
    return () => clearInterval(timer)
  }, [waiting, reload])

  const openLimits = (user: Account) => {
    if (dirty && !window.confirm('Close this form without saving the limits?')) return
    if (editing?.id === user.id) return setEditing(null)
    const saved = ownOf(user.limits)
    setEditing({ id: user.id, saved, drafts: draftsOf(saved) })
    settings.reload()
  }
  const closeLimits = (user: Account) => {
    setEditing(null)
    list.current?.querySelector<HTMLElement>(`#limits-${user.id}`)?.focus()
  }

  const showLink = (link: NewLink) => setLinks(old => [link, ...old.filter(other => other.id !== link.id)])

  /** Asks, runs a change and loads the list again, also after an error: the list may be the reason for it */
  const act = async (question: string | null, change: () => Promise<unknown>, done: string) => {
    if (busy.current || (question && !window.confirm(question))) return
    busy.current = true
    setError(null)
    setHeldCases(false)
    setMessage('')
    try {
      await change()
      setMessage(done)
    } catch (e) {
      setError((e as Error).message)
      setHeldCases(e instanceof ApiError && e.code === 'on_hold')
    }
    await reload()
    busy.current = false
  }
  const askToDelete = (user: Account) => act(null, async () => {
    const first = await deleteUser(user.id)
    if (first) setDeleting({ id: user.id, first })
  }, '')
  const put = (user: Account, changes: { role?: string; is_active?: boolean }) => api.put(`/api/admin/users/${user.id}`, changes)
  const forget = (id: number) => setLinks(old => old.filter(link => link.id !== id))

  if (failure instanceof ApiError && [401, 403].includes(failure.status)) return <ErrorPage error={failure} />

  const found = users?.filter(u => `${u.username} ${u.email ?? ''}`.toLowerCase().includes(search.trim().toLowerCase())) ?? []
  return (
    <div className="space-y-6">
      {links.map(link => (
        <SetupLinkCard key={link.token} link={link} onDone={() => { forget(link.id); heading.current?.focus() }} />
      ))}
      <AddUser onAdded={link => { showLink(link); setError(null); setMessage(''); reload() }} />

      <Card ref={list}>
        <CardContent className="space-y-4 p-5">
          <div className="flex flex-wrap items-center gap-3">
            <h2 ref={heading} tabIndex={-1} className="text-lg font-semibold outline-none">Users{users && ` (${users.length})`}</h2>
            <Input className="w-56 sm:ml-auto" aria-label="Search users" placeholder="Search name or email" value={search} onChange={e => setSearch(e.target.value)} />
          </div>
          {error && (
            <p role="alert" className="text-sm text-danger">
              {error}{heldCases && <>. <AppLink className="underline" href="/admin/holds">Open the cases</AppLink></>}
            </p>
          )}
          <p role="status" className="text-sm empty:hidden">{message}</p>
          {failure !== null && <LoadFailed what="the users" error={failure} onRetry={reload} />}
          {!users && failure === null && <p className="text-sm text-muted-foreground">Loading…</p>}
          {users?.length === 1 && users[0].id === self && <p className="text-sm text-muted-foreground">Only you have an account so far.</p>}
          {users && found.length === 0 && <p className="text-sm italic text-muted-foreground">No user matches.</p>}
          <LongList key={search} items={found}>
            {shown => (
              <ul className="divide-y">
                {shown.map(user => (
                  <Row key={user.id} user={user} isSelf={user.id === self}
                    limits={editing?.id !== user.id ? null : (
                      <UserLimits user={user} settings={settings.data} changes={changes} drafts={editing.drafts}
                        onChange={drafts => setEditing({ ...editing, drafts })} onCancel={() => closeLimits(user)}
                        onSaved={() => { closeLimits(user); act(null, async () => {}, `The limits of ${user.username} are saved.`) }} />
                    )}
                    onLimits={() => openLimits(user)}
                    onRole={() => user.role === 'admin'
                      ? act(QUESTIONS.removeAdmin(user), () => put(user, { role: 'user' }), `${user.username} is a normal user now.`)
                      : act(QUESTIONS.makeAdmin(user), () => put(user, { role: 'admin' }), `${user.username} is an administrator now.`)}
                    onActive={() => user.is_active
                      ? act(QUESTIONS.deactivate(user), async () => { await put(user, { is_active: false }); forget(user.id) }, `${user.username} is deactivated.`)
                      : act(null, () => put(user, { is_active: true }), `${user.username} is active again.${user.has_password ? '' : ' Make a setup link, so that they can choose a password.'}`)}
                    onLink={() => act(QUESTIONS.newLink(user), async () => {
                      const { data } = await api.post(`/api/admin/users/${user.id}/link`)
                      showLink({ ...data, username: user.username })
                    }, '')}
                    onDelete={() => askToDelete(user)}
                    onEnd={() => act(QUESTIONS.endSessions(user), () => api.post(`/api/admin/users/${user.id}/end-sessions`), `All sessions of ${user.username} have ended.`)}
                  />
                ))}
              </ul>
            )}
          </LongList>
        </CardContent>
      </Card>
      {deleting && (
        <DeleteUser {...deleting} onClose={() => setDeleting(null)}
          onDone={() => {
            const { id, first } = deleting
            setDeleting(null)
            forget(id)
            if (editing?.id === id) setEditing(null)
            act(null, async () => {}, `${first.username} is being deleted, and cannot log in any more. The name disappears from the list when it is finished.`)
          }}
          onRefused={e => { setDeleting(null); act(null, () => Promise.reject(e), '') }} />
      )}
    </div>
  )
}

type RowProps = { user: Account; isSelf: boolean; limits: ReactNode; onLimits: () => void; onRole: () => void; onActive: () => void; onLink: () => void; onEnd: () => void; onDelete: () => void }

function Row({ user, isSelf, limits, onLimits, onRole, onActive, onLink, onEnd, onDelete }: RowProps) {
  const login = loginState(user)
  const own = user.limits.filter(limit => limit.own !== 'default')
  return (
    <li className="space-y-2 py-4 text-sm" data-user={user.username}>
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <span className="font-medium">{user.username}{isSelf && ' (you)'}</span>
        <span className={user.role === 'admin' ? 'font-medium' : 'text-muted-foreground'}>{ROLES[user.role] ?? user.role}</span>
        {login && <span className={user.is_active ? '' : 'text-danger'}>{login.text}{login.until && ` ${time(login.until)}`}</span>}
      </div>
      <p className="text-xs text-muted-foreground">Since {day(user.created_at)}{user.email && ` · ${user.email}`}</p>
      {own.length > 0 && (
        <p className="text-xs text-muted-foreground">Own limits: {own.map(limit => `${LIMITS[limit.name].label} ${valueText(limit.own)}`).join(', ')}</p>
      )}
      {isSelf && (
        <p className="text-xs text-muted-foreground">
          Of your own account you can change only the limits here, so that an administrator always remains. Your name and password
          are in your <AppLink className="underline" href="/profile">profile</AppLink>; another administrator can change the rest.
        </p>
      )}
      {!user.deleting && <>
        {/* The first ones always exist, so the focus stays on them after a change */}
        <div className="flex flex-wrap gap-2">
          {!isSelf && <>
            <Button size="sm" variant="outline" onClick={onRole}>{user.role === 'admin' ? 'Remove admin role' : 'Make admin'}<Of user={user} /></Button>
            <Button size="sm" variant="outline" onClick={onActive}>{user.is_active ? 'Deactivate' : 'Activate'}<Of user={user} /></Button>
            {user.is_active && <Button size="sm" variant="outline" onClick={onLink}>New setup link<Of user={user} /></Button>}
            {user.is_active && user.has_password && <Button size="sm" variant="outline" onClick={onEnd}>End sessions<Of user={user} /></Button>}
          </>}
          {!isSelf && <Button size="sm" variant="outline" onClick={onDelete}>Delete…<Of user={user} /></Button>}
          <Button size="sm" variant="outline" id={`limits-${user.id}`} aria-expanded={limits !== null} onClick={onLimits}>Limits<Of user={user} /></Button>
        </div>
        {limits}
      </>}
    </li>
  )
}

/** The buttons of all rows look the same. This tells them apart for screen readers */
const Of = ({ user }: { user: Account }) => <span className="sr-only">: {user.username}</span>

function AddUser({ onAdded }: { onAdded: (link: NewLink) => void }) {
  const [username, setUsername] = useState('')
  const [role, setRole] = useState('user')
  const [error, setError] = useState<string | null>(null)
  const [needsOperator, setNeedsOperator] = useState(false)
  const [busy, setBusy] = useState(false)
  const name = username.trim()

  const add = async () => {
    setBusy(true)
    setError(null)
    try {
      const { data } = await api.post('/api/admin/users', { username: name, role })
      setUsername('')
      setRole('user')
      setNeedsOperator(false)
      onAdded({ ...data, username: name })
    } catch (e) {
      const missing = e instanceof ApiError && e.code === 'operator_missing'
      setNeedsOperator(missing)
      if (!missing) setError((e as Error).message)
    }
    setBusy(false)
  }
  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (busy || (role === 'admin' && !window.confirm(QUESTIONS.addAdmin(name)))) return
    add()
  }

  return (
    <Card>
      <CardContent className="p-5">
        {needsOperator ? (
          <OperatorForm reason={`Users must be able to see it. After that, ${name} is added.`} onSaved={add} onCancel={() => setNeedsOperator(false)} />
        ) : (
          <form onSubmit={submit} className="space-y-3">
            <div>
              <h2 className="text-lg font-semibold">Add a user</h2>
              <p className="text-sm text-muted-foreground">You get a link for them. With it they choose their own password, which you never see.</p>
            </div>
            {isThisComputer(window.location.hostname) && (
              <p role="note" className="rounded-md border border-yellow-500 p-3 text-sm">
                You use the app at <strong>{window.location.hostname}</strong>. A link made here opens only on this computer. For people at other
                computers, ForensiScrape must run on a server they can reach.{' '}
                <AppLink className="underline" href="/docs/getting-started/install-docker">How to install it on a server</AppLink>
              </p>
            )}
            <div className="grid gap-3 sm:grid-cols-2">
              <TextField label="New username" required maxLength={20} autoComplete="off" hint="3 to 20 letters, digits or _" value={username} onChange={setUsername} />
              <div className="space-y-1">
                <label htmlFor="new-role" className="text-sm font-medium">Role</label>
                <select id="new-role" value={role} onChange={e => setRole(e.target.value)} className="h-9 w-full rounded-md border border-input bg-background px-3 text-sm">
                  <option value="user">User</option>
                  <option value="admin">Administrator</option>
                </select>
              </div>
            </div>
            {error && <p role="alert" className="text-sm text-danger">{error}</p>}
            <Button type="submit" aria-disabled={busy}>{busy ? 'Adding…' : 'Add and make a link'}</Button>
          </form>
        )}
      </CardContent>
    </Card>
  )
}
