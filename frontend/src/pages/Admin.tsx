import type { ReactNode } from 'react'
import AbuseSettings from '../components/AbuseSettings'
import AdminCases from '../components/AdminCases'
import AdminLog from '../components/AdminLog'
import AppLink from '../components/AppLink'
import CrawlRequests from '../components/CrawlRequests'
import HiddenPages from '../components/HiddenPages'
import InstallSettings from '../components/InstallSettings'
import Users from '../components/Users'
import { ADMIN_PAGES, isAdminPage, type AdminPage } from '../services/routes'
import type { UserInfo } from '../services/types'
import Agents from './Agents'
import Crawler from './Crawler'
import ErrorPage from './ErrorPage'

/** /admin/<page>, and /admin/crawler/requests. The menu leads from one to the other */
export default function Admin({ path, user }: { path: string; user: UserInfo }) {
  const [, , name = '', part] = path.split('/')
  const requests = name === 'crawler' && part === 'requests'
  if (!isAdminPage(name) || (part !== undefined && !requests)) return <ErrorPage error={404} />

  const pages: Record<AdminPage, ReactNode> = {
    crawler: <><CrawlerParts requests={requests} />{requests ? <CrawlRequests /> : <Crawler />}</>,
    agents: <Agents />,
    users: <Users self={user.id} />,
    pages: <HiddenPages />,
    holds: <AdminCases />,
    settings: <><AbuseSettings /><InstallSettings /></>,
    log: <AdminLog />,
  }
  const hasHeading = name === 'agents' || (name === 'crawler' && !requests)
  return (
    <div className="space-y-6">
      {!hasHeading && (
        <div>
          <h1 className="text-2xl font-semibold">{ADMIN_PAGES[name]}</h1>
          <p className="mt-1 text-sm text-muted-foreground">{name === 'users' && 'Who may use this installation. '}Every change is written to the log.</p>
        </div>
      )}
      {pages[name]}
    </div>
  )
}

function CrawlerParts({ requests }: { requests: boolean }) {
  const look = (active: boolean) => `rounded-md px-3 py-1.5 text-sm ${active ? 'bg-neutral-200 font-medium dark:bg-neutral-800' : 'hover:bg-neutral-100 dark:hover:bg-neutral-900'}`
  return (
    <nav aria-label="Crawler" className="flex flex-wrap gap-2 border-b pb-3">
      <AppLink href="/admin/crawler" aria-current={requests ? undefined : 'page'} className={look(!requests)}>Sites</AppLink>
      <AppLink href="/admin/crawler/requests" aria-current={requests ? 'page' : undefined} className={look(requests)}>Requests of users</AppLink>
    </nav>
  )
}
