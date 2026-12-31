import type { ComponentType } from 'react'
import {
  Ban, Clock, CloudOff, FileQuestion, FileWarning, GitCompare, Lock, ServerCrash, ServerOff, Timer, TriangleAlert, WifiOff,
} from 'lucide-react'
import { ApiError } from '../services/api'
import { loginPath } from '../services/loginReturn'
import { Button } from '../components/ui/button'

type Action = 'home' | 'login' | 'retry' | 'back'
type Content = { icon: ComponentType<{ className?: string }>; title: string; text: string; actions: Action[] }

const PAGES: Record<number, Content> = {
  0: {
    icon: WifiOff,
    title: 'Cannot reach the server',
    text: 'Check your connection. If it works, the server may be starting or down.',
    actions: ['retry'],
  },
  400: {
    icon: TriangleAlert,
    title: 'This request is not valid',
    text: 'The address may be incomplete or mistyped.',
    actions: ['back', 'home'],
  },
  401: {
    icon: Lock,
    title: 'Please log in',
    text: 'Your session has ended, or this page needs an account.',
    actions: ['login'],
  },
  403: {
    icon: Ban,
    title: 'You do not have access to this page',
    text: 'Your account does not have the role it needs. An administrator can change that.',
    actions: ['home', 'back'],
  },
  404: {
    icon: FileQuestion,
    title: 'Page not found',
    text: 'It may have been moved or removed, or the address is mistyped.',
    actions: ['home', 'back'],
  },
  408: {
    icon: Timer,
    title: 'The request took too long',
    text: 'The connection may be slow. Try again.',
    actions: ['retry', 'home'],
  },
  409: {
    icon: GitCompare,
    title: 'This has changed in the meantime',
    text: 'Reload to see the current state, then try again.',
    actions: ['retry', 'home'],
  },
  413: {
    icon: FileWarning,
    title: 'That is too large',
    text: 'The server does not accept this much data at once. Send less and try again.',
    actions: ['back', 'home'],
  },
  429: {
    icon: Clock,
    title: 'Too many requests',
    text: 'Wait a few minutes, then try again.',
    actions: ['retry', 'home'],
  },
  500: {
    icon: ServerCrash,
    title: 'Something went wrong',
    text: 'This is a fault on our side, not something you did. Try again, and tell an administrator if it keeps happening.',
    actions: ['retry', 'home'],
  },
  502: {
    icon: ServerOff,
    title: 'The application is not answering',
    text: 'It may be restarting. This usually takes less than a minute.',
    actions: ['retry'],
  },
  503: {
    icon: CloudOff,
    title: 'Temporarily unavailable',
    text: 'The database or another service is not ready. Scrapes that are running will continue.',
    actions: ['retry', 'home'],
  },
  504: {
    icon: Timer,
    title: 'The application is too slow to answer',
    text: 'It may be busy. Try again in a moment.',
    actions: ['retry', 'home'],
  },
}

const go = (path: string) => {
  window.history.pushState({}, '', path)
  window.dispatchEvent(new PopStateEvent('popstate'))
}
const ACTIONS: Record<Action, { label: string; run: () => void }> = {
  home: { label: 'Go to the dashboard', run: () => go('/dashboard') },
  login: { label: 'Log in', run: () => window.location.assign(loginPath()) },
  retry: { label: 'Try again', run: () => window.location.reload() },
  back: { label: 'Go back', run: () => (window.history.length > 1 ? window.history.back() : go('/dashboard')) },
}

type Props = {
  /** An HTTP status (0: no answer), or whatever a request threw */
  error: unknown
  /** Shown while something keeps trying in the background */
  retrying?: boolean
  /** Instead of the usual text for this status */
  text?: string
}

export default function ErrorPage({ error, retrying, text: ownText }: Props) {
  const status = typeof error === 'number' ? error : error instanceof ApiError ? error.status : 500
  const { icon: Icon, title, text, actions } = PAGES[status] ?? PAGES[status >= 500 ? 500 : 400]

  return (
    <div role="alert" className="flex min-h-[70vh] flex-col items-center justify-center px-6 text-center">
      <Icon className="h-10 w-10 text-muted-foreground" />
      {status > 0 && <p className="mt-6 text-sm font-medium text-muted-foreground">Error {status}</p>}
      <h1 className="mt-2 text-2xl font-semibold">{title}</h1>
      <p className="mt-3 max-w-md text-sm text-muted-foreground">{ownText ?? text}</p>
      {retrying && <p className="mt-3 text-sm">Trying again automatically…</p>}
      <div className="mt-8 flex flex-wrap justify-center gap-3">
        {actions.map((name, i) => (
          <Button key={name} variant={i === 0 ? 'default' : 'secondary'} onClick={ACTIONS[name].run}>
            {ACTIONS[name].label}
          </Button>
        ))}
      </div>
    </div>
  )
}
