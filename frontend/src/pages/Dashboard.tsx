import { useEffect, useState } from 'react'
import AppLink from '../components/AppLink'
import FirstSteps from '../components/FirstSteps'
import api from '../services/api'
import type { ScrapSession } from '../services/types'
import { cleanTitle, hostOf } from '../services/utils'
import ErrorPage from './ErrorPage'
import {
  Card,
  CardContent,
  CardHeader,
  CardTitle,
} from '@/components/ui/card'
import {
  Database,
  Activity,
  ArrowUpRight,
  Clock,
  type LucideIcon,
} from 'lucide-react'

type DashboardData = {
  user_data: { username: string; email: string; role: string | null }
  scrap_counts: number
}

export default function Dashboard() {
  const [data, setData] = useState<DashboardData | null>(null)
  const [failure, setFailure] = useState<unknown>(null)
  const [sessions, setSessions] = useState<ScrapSession[] | null>(null)
  const [sessionsError, setSessionsError] = useState<string | null>(null)

  useEffect(() => {
    api
      .get('/api/dashboard')
      .then(r => setData(r.data))
      .catch(setFailure)
    api
      .get('/api/scrap/my-scraps?limit=5&latest=1')
      .then(r => setSessions(r.data))
      .catch((e: Error) => setSessionsError(e.message))
  }, [])

  if (failure) return <ErrorPage error={failure} />

  const greeting =
    new Date().getHours() < 12
      ? 'morning'
      : new Date().getHours() < 18
      ? 'afternoon'
      : 'evening'

  return (
    <div className="px-6 py-6 space-y-10 max-w-5xl">
      {/* ───────── Header (Notion-style) ───────── */}
      <div className="space-y-2">
        <div className="flex items-center gap-2 text-sm text-muted-foreground">
          <Clock className="h-4 w-4" />
          {new Date().toLocaleDateString('en-US', {
            weekday: 'long',
            month: 'long',
            day: 'numeric',
          })}
        </div>

        <h1 className="text-3xl font-semibold">
          Good {greeting}
        </h1>

        <p className="text-muted-foreground">
          {data
            ? `Welcome, ${data.user_data.username}`
            : 'Welcome to your dashboard'}
        </p>
      </div>

      {data && sessions && <FirstSteps isAdmin={data.user_data.role === 'admin'} hasPages={sessions.length > 0} />}

      {/* ───────── Overview (flat, Notion-like) ───────── */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base ">
            Overview
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-3 text-sm">
          <StatRow
            icon={Database}
            label="Scraping Sessions"
            value={data && `${data.scrap_counts} completed`}
          />
          <StatRow
            icon={Activity}
            label="Account Role"
            value={data && (data.user_data.role ?? 'None')}
          />
        </CardContent>
      </Card>

      {/* ───────── Quick Actions (link-style) ───────── */}
      <div className="space-y-3">
        <h2 className="text-base font-medium">
          Quick actions
        </h2>

        <ActionLink
          title="Start new scrape"
          description="Begin a new web scraping session"
          to="scrap"
        />

        <ActionLink
          title="View all scraps"
          description="Browse your scraping history"
          to="my-scraps"
        />
      </div>

      {/* ───────── Recent Activity ───────── */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">
            Recent activity
          </CardTitle>
        </CardHeader>
        <CardContent>
          <Recent sessions={sessions} error={sessionsError} />
        </CardContent>
      </Card>
    </div>
  )
}

/* ───────── Small components ───────── */

function Recent({ sessions, error }: { sessions: ScrapSession[] | null; error: string | null }) {
  if (error) return <p role="alert" className="text-sm text-danger">Could not load your last scrapes: {error}</p>
  if (!sessions) return <p className="text-sm text-muted-foreground">Loading…</p>
  if (sessions.length === 0) {
    return (
      <div className="py-10 text-center text-sm text-muted-foreground">
        No scrapes yet.
        <div className="text-xs mt-1">
          The last pages you scraped will appear here.
        </div>
      </div>
    )
  }
  // No times here yet: the backend sends created_at in local time but marks it as GMT
  return (
    <ul className="divide-y text-sm">
      {sessions.map(({ id, content_summary: s }) => (
        <li key={id}>
          <AppLink
            href={s.final_url ? `/scrap-detail/${id}/${encodeURIComponent(s.final_url)}` : '/my-scraps'}
            className="block py-3 hover:underline"
          >
            <span className="font-medium break-words">{cleanTitle(s.title) || 'No title'}</span>
            <span className="block text-xs text-muted-foreground break-all">{hostOf(s.final_url)}</span>
          </AppLink>
        </li>
      ))}
    </ul>
  )
}

function StatRow({
  icon: Icon,
  label,
  value,
}: {
  icon: LucideIcon
  label: string
  value: string | null // null while loading
}) {
  return (
    <div className="flex items-center gap-3">
      <Icon className="h-4 w-4 text-muted-foreground" />
      <div className="flex-1">{label}</div>
      <div className="text-muted-foreground">
        {value ?? 'Loading…'}
      </div>
    </div>
  )
}

function ActionLink({
  title,
  description,
  to
}: {
  title: string
  description: string
  to:string
}) {
  const onClick = (e: React.MouseEvent) => {
    e.preventDefault()
    window.history.pushState({}, '', `/${to}`)
    window.dispatchEvent(new PopStateEvent('popstate'))
  }

  return (
    <a
      href={`/${to}`}
      onClick={onClick}
      className="group flex items-center justify-between rounded-md border p-4 hover:bg-muted/40 transition"
    >
      <div>
        <div className="font-medium group-hover:underline">
          {title}
        </div>
        <div className="text-sm text-muted-foreground">
          {description}
        </div>
      </div>
      <ArrowUpRight className="h-4 w-4 text-muted-foreground group-hover:text-foreground" />
    </a>
  )
}
