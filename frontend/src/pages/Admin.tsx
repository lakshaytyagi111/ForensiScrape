import AdminCases from '../components/AdminCases'
import AdminLog from '../components/AdminLog'
import AppLink from '../components/AppLink'
import CrawlRequests from '../components/CrawlRequests'
import HiddenPages from '../components/HiddenPages'
import InstallSettings from '../components/InstallSettings'
import Users from '../components/Users'
import type { UserInfo } from '../services/types'
import ErrorPage from './ErrorPage'

const TABS = ['users', 'settings', 'requests', 'pages', 'cases', 'log'] as const
const NAMES = { users: 'Users', settings: 'Settings', requests: 'Crawl requests', pages: 'Hidden pages', cases: 'Cases', log: 'Log' }

export default function Admin({ path, user }: { path: string; user: UserInfo }) {
  const wanted = path.split('/')[2] || 'users'
  const open = TABS.find(tab => tab === wanted)
  if (!open) return <ErrorPage error={404} />
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold">Administration: {NAMES[open]}</h1>
        <p className="mt-1 text-sm text-muted-foreground">{open === 'users' && 'Who may use this installation. '}Every change is written to the log.</p>
      </div>
      <nav aria-label="Administration" className="flex flex-wrap gap-2 border-b pb-3">
        {TABS.map(tab => (
          <AppLink key={tab} href={`/admin/${tab}`} aria-current={tab === open ? 'page' : undefined}
            className={`rounded-md px-3 py-1.5 text-sm ${tab === open ? 'bg-neutral-200 font-medium dark:bg-neutral-800' : 'hover:bg-neutral-100 dark:hover:bg-neutral-900'}`}>
            {NAMES[tab]}
          </AppLink>
        ))}
      </nav>
      {open === 'users' && <Users self={user.id} />}
      {open === 'settings' && <InstallSettings />}
      {open === 'requests' && <CrawlRequests />}
      {open === 'pages' && <HiddenPages />}
      {open === 'cases' && <AdminCases />}
      {open === 'log' && <AdminLog />}
    </div>
  )
}
