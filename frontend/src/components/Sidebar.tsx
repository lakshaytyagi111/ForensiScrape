import React, { useState } from 'react'
import {
  Home,
  Radar,
  Database,
  BookOpen,
  Bug,
  Bot,
  MessageSquare,
  Key,
  User,
  LogOut,
  Settings
} from 'lucide-react'
import { cn } from '@/lib/utils'
import api from '@/services/api'
import type { UserInfo } from '@/services/types'
import { confirmLeaving, forgetUnsaved } from '@/services/unsaved'

function getActiveRoute() {
  const path = window.location.pathname.replace(/^\//, '')
  return path.split('/')[0] || 'dashboard'
}

function getDisplayName(user: UserInfo | null) {
  return user?.username || 'User'
}

function getAvatarLetter(user: UserInfo | null) {
  return getDisplayName(user).charAt(0).toUpperCase()
}

const NavLink: React.FC<{
  to: string
  icon: React.ReactNode
  children: React.ReactNode
}> = ({ to, icon, children }) => {
  const active = getActiveRoute() === to

  const onClick = (e: React.MouseEvent) => {
    e.preventDefault()
    window.history.pushState({}, '', `/${to}`)
    window.dispatchEvent(new PopStateEvent('popstate'))
  }

  return (
    <a
      href={`/${to}`}
      onClick={onClick}
      aria-current={active ? 'page' : undefined}
      className={cn(
        'group flex items-center gap-3 px-3 py-1.5 rounded-md text-sm transition',
        active
          ? 'bg-neutral-100 dark:bg-neutral-800'
          : 'text-neutral-600 dark:text-neutral-400 hover:bg-neutral-100 dark:hover:bg-neutral-800'
      )}
    >
      {icon}
      <span>{children}</span>
    </a>
  )
}

export default function Sidebar({ user, onLoggedOut }: { user: UserInfo | null; onLoggedOut: () => void }) {
  const [failed, setFailed] = useState(false)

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

  return (
    <div className="h-full flex flex-col border-r border-neutral-200 dark:border-neutral-800">
      {/* Header */}
      <div className="p-4">
        <div className="flex items-center gap-2 font-semibold">
          <Radar className="w-4 h-4" />
          ForensiScrape
        </div>
      </div>

      {/* Nav */}
      <nav aria-label="Main" className="flex-1 px-2 space-y-1">
        <NavLink to="dashboard" icon={<Home className="w-4 h-4" />}>
          Dashboard
        </NavLink>
        <NavLink to="scrap" icon={<Radar className="w-4 h-4" />}>
          Start Scrap
        </NavLink>
        <NavLink to="my-scraps" icon={<Database className="w-4 h-4" />}>
          My Scraps
        </NavLink>
        <NavLink to="investigator" icon={<MessageSquare className="w-4 h-4" />}>
          Investigation chat
        </NavLink>
        <NavLink to="api-keys" icon={<Key className="w-4 h-4" />}>
          API Keys
        </NavLink>
        {/* The server checks the role again on every request */}
        {user?.role === 'admin' && (
          <NavLink to="crawler" icon={<Bug className="w-4 h-4" />}>
            Crawler
          </NavLink>
        )}
        {user?.role === 'admin' && (
          <NavLink to="agents" icon={<Bot className="w-4 h-4" />}>
            Agents
          </NavLink>
        )}
        {user?.role === 'admin' && (
          <NavLink to="admin" icon={<Settings className="w-4 h-4" />}>
            Administration
          </NavLink>
        )}
        <NavLink to="profile" icon={<User className="w-4 h-4" />}>
          Profile
        </NavLink>
        <NavLink to="docs" icon={<BookOpen className="w-4 h-4" />}>
          Docs
        </NavLink>

        <button
          onClick={logout}
          className="w-full flex items-center gap-3 px-3 py-1.5 text-sm text-danger hover:bg-red-50 dark:hover:bg-red-900/20 rounded-md"
        >
          <LogOut className="w-4 h-4" />
          Logout
        </button>
        {failed && <p role="alert" className="px-3 text-sm text-danger">You are still logged in. The server did not answer.</p>}
      </nav>

      {/* Footer */}
      <div className="p-3 border-t border-neutral-200 dark:border-neutral-800 flex items-center gap-2">
        <div className="w-6 h-6 rounded-full bg-gradient-to-br from-blue-500 to-purple-600 text-white flex items-center justify-center text-xs">
          {getAvatarLetter(user)}
        </div>
        <div className="text-sm truncate">{getDisplayName(user)}</div>
      </div>
    </div>
  )
}
