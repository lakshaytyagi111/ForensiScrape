import { useState, type ReactNode } from 'react'
import { Bell, BookOpen, Bot, Bug, Database, EyeOff, Folder, LogOut, MessageSquare, Radar, ScrollText, Settings, ShieldCheck, Users } from 'lucide-react'
import { cn } from '@/lib/utils'
import type { Alerts } from '@/services/alerts'
import api from '@/services/api'
import { ADMIN_PAGES, type AdminPage } from '@/services/routes'
import type { UserInfo } from '@/services/types'
import { confirmLeaving, forgetUnsaved } from '@/services/unsaved'
import AppLink from './AppLink'

const ICON = 'w-4 h-4 shrink-0'
const ADMIN_ICONS: Record<AdminPage, ReactNode> = {
  crawler: <Bug className={ICON} />,
  agents: <Bot className={ICON} />,
  users: <Users className={ICON} />,
  pages: <EyeOff className={ICON} />,
  holds: <ShieldCheck className={ICON} />,
  settings: <Settings className={ICON} />,
  log: <ScrollText className={ICON} />,
}

type Props = {
  path: string
  user: UserInfo | null
  alerts: Alerts | null
  onLoggedOut: () => void
}

export default function Sidebar({ path, user, alerts, onLoggedOut }: Props) {
  const [failed, setFailed] = useState(false)
  const name = user?.username || 'User'
  const results = alerts?.watches ?? 0
  const waiting: Partial<Record<AdminPage, number>> = { crawler: alerts?.to_decide?.requests, agents: alerts?.to_decide?.proposals, pages: alerts?.to_decide?.pages }

  const logout = async () => {
    if (!confirmLeaving()) return // ask before the session ends, not after
    setFailed(false)
    try {
      await api.get('/api/logout')
    } catch {
      setFailed(true)
      return
    }
    forgetUnsaved()
    onLoggedOut()
  }
  const link = (to: string, icon: ReactNode, label: ReactNode) => {
    const active = path === to || path.startsWith(`${to}/`)
    return (
      <AppLink
        href={to}
        aria-current={active ? 'page' : undefined}
        className={cn(
          'flex items-center gap-3 px-3 py-1.5 rounded-md text-sm transition',
          active ? 'bg-neutral-100 dark:bg-neutral-800' : 'text-neutral-600 dark:text-neutral-400 hover:bg-neutral-100 dark:hover:bg-neutral-800',
        )}
      >
        {icon}
        <span className="min-w-0 truncate">{label}</span>
      </AppLink>
    )
  }

  return (
    <div className="h-full flex flex-col border-r border-neutral-200 dark:border-neutral-800">
      <div className="p-4">
        <div className="flex items-center gap-2 font-semibold">
          <Radar className="w-4 h-4" />
          ForensiScrape
        </div>
      </div>

      <nav aria-label="Main" className="flex-1 space-y-1 overflow-y-auto px-2 pb-3">
        {link('/pages', <Database className={ICON} />, 'Saved pages')}
        {link('/cases', <Folder className={ICON} />, 'Cases')}
        {link('/watches', <Bell className={ICON} />, <>Watches{results > 0 && ` (${results} new)`}</>)}
        {link('/chat', <MessageSquare className={ICON} />, 'Chat')}

        {/* The server checks the role again on every request */}
        {user?.role === 'admin' && (
          <div role="group" aria-labelledby="menu-admin" className="space-y-1 pt-3">
            <p id="menu-admin" className="px-3 pb-1 text-xs font-medium text-muted-foreground">Administration</p>
            {(Object.keys(ADMIN_PAGES) as AdminPage[]).map(page => <div key={page}>{link(`/admin/${page}`, ADMIN_ICONS[page], <>{ADMIN_PAGES[page]}{waiting[page] ? <> ({waiting[page]}<span className="sr-only"> to decide</span>)</> : null}</>)}</div>)}
          </div>
        )}

        <div className="mt-3 space-y-1 border-t border-neutral-200 pt-3 dark:border-neutral-800">
          {link('/docs', <BookOpen className={ICON} />, 'Docs')}
          {link('/profile', (
            <span aria-hidden="true" className="flex h-4 w-4 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-blue-500 to-purple-600 text-[10px] text-white">
              {name.charAt(0).toUpperCase()}
            </span>
          ), <><span className="sr-only">Your account: </span>{name}</>)}
          <button
            onClick={logout}
            className="w-full flex items-center gap-3 px-3 py-1.5 text-sm text-danger hover:bg-red-50 dark:hover:bg-red-900/20 rounded-md"
          >
            <LogOut className={ICON} />
            Log out
          </button>
          {failed && <p role="alert" className="px-3 text-sm text-danger">You are still logged in. The server did not answer.</p>}
        </div>
      </nav>

      <p className="flex flex-wrap gap-x-3 px-5 py-3 text-xs text-muted-foreground">
        <AppLink className="hover:underline" href="/policy">Acceptable use policy</AppLink>
        <AppLink className="hover:underline" href="/privacy">Privacy</AppLink>
      </p>
    </div>
  )
}
