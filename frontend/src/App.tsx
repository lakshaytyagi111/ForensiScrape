import { Suspense, lazy, useEffect, useRef, useState } from 'react'
import './index.css'

import { AlertBanner } from './components/Alerts'
import Footer from './components/Footer'
import Header from './components/Header'
import Sidebar from './components/Sidebar'

import Dashboard from './pages/Dashboard'
import Login from './pages/Login'
import Register from './pages/Register'
import Scrap from './pages/Scrap'
import MyScraps from './pages/MyScraps'
import ScrappedData from './pages/ScrappedData'
import Profile from './pages/Profile'
import Crawler from './pages/Crawler'
import Agents from './pages/Agents'
import Admin from './pages/Admin'
import Setup from './pages/Setup'
import Investigator from './pages/Investigator'
import GuestHome from './pages/GuestHome'
import ErrorPage from './pages/ErrorPage'
import ErrorBoundary from './components/ErrorBoundary'
import Updating from './components/Updating'

import { useAlerts } from './hooks/useAlerts'
import { usePageFocus } from './hooks/usePageFocus'
import { countOf } from './services/alerts'
import api, { listen, type UpdateState } from './services/api'
import { loginPath, safePath } from './services/loginReturn'
import { titleOf } from './services/routes'
import type { UserInfo } from './services/types'
import { forgetUnsaved, mayOpenNewAddress } from './services/unsaved'

// Loaded only when opened: the texts and their renderer are large
const Docs = lazy(() => import('./pages/Docs'))
const Legal = lazy(() => import('./pages/Legal'))

type RouteKey =
  | 'dashboard'
  | 'login'
  | 'register'
  | 'scrap'
  | 'my-scraps'
  | 'scrap-detail'
  | 'profile'
  | 'crawler'
  | 'agents'
  | 'admin'
  | 'setup'
  | 'investigator'
  | 'docs'
  | 'policy'
  | 'privacy'

const PUBLIC_ROUTES: RouteKey[] = ['login', 'register']
const PROTECTED_ROUTES: RouteKey[] = [
  'scrap',
  'my-scraps',
  'scrap-detail',
  'profile',
  'crawler',
  'agents',
  'admin',
  'investigator',
]

// For everybody, and also while the backend is down: that is when the docs are needed most
const OPEN_ROUTES: RouteKey[] = ['docs', 'policy', 'privacy']

const KNOWN_ROUTES: string[] = ['dashboard', 'setup', ...OPEN_ROUTES, ...PUBLIC_ROUTES, ...PROTECTED_ROUTES]

const routeOf = (path: string) => (path.replace(/^\//, '').split('/')[0] as RouteKey) || 'dashboard'

function usePath() {
  const [path, setPath] = useState(() => window.location.pathname)

  useEffect(() => {
    const onPop = () => {
      if (!mayOpenNewAddress()) return
      setPath(window.location.pathname)
    }
    window.addEventListener('popstate', onPop)
    return () => window.removeEventListener('popstate', onPop)
  }, [])

  return path
}

export default function App() {
  const path = usePath()
  const route = routeOf(path)

  const [authChecked, setAuthChecked] = useState(false)
  const [isAuthenticated, setIsAuthenticated] = useState(false)
  const [user, setUser] = useState<UserInfo | null>(null)
  const [failure, setFailure] = useState<unknown>(null)
  const [logins, setLogins] = useState(0) // a login: ask again who this is
  const [updating, setUpdating] = useState<UpdateState | null>(null)
  const wasIn = useRef(false)
  const [theme, setTheme] = useState<'light' | 'dark'>(() => {
    try {
      const stored = localStorage.getItem('theme')
      if (stored === 'light' || stored === 'dark') return stored
    } catch {
      // storage is blocked: use the system's theme
    }
    return window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
  })

  // Another administrator can end a session at any time. Asking again also tells it from a wrong password, which is a 401 too
  useEffect(() => listen({
    unauthorized: () => { if (wasIn.current) setLogins(n => n + 1) },
    updating: setUpdating,
  }), [])

  useEffect(() => {
    let stopped = false
    let timer: ReturnType<typeof setTimeout> | undefined

    const checkAuth = async () => {
      try {
        const res = await api.get('/api/check-auth')
        if (stopped) return
        const here = routeOf(window.location.pathname)
        if (wasIn.current && !res.authenticated && (here === 'dashboard' || PROTECTED_ROUTES.includes(here))) {
          forgetUnsaved() // it cannot be saved any more, so there is nothing to ask
          window.history.replaceState({ notice: 'ended' }, '', loginPath())
          window.dispatchEvent(new PopStateEvent('popstate'))
        }
        wasIn.current = Boolean(res.authenticated)
        setIsAuthenticated(Boolean(res.authenticated))
        setUser(res.user ?? null)
        setAuthChecked(true)
      } catch (e) {
        setFailure(e)
        // No answer does not mean logged out: keep the current state and ask again
        if (!stopped) timer = setTimeout(checkAuth, 3000)
      }
    }

    checkAuth()
    return () => {
      stopped = true
      clearTimeout(timer)
    }
  }, [route, logins])

  // apply theme to document
  useEffect(() => {
    try {
      if (theme === 'dark') {
        document.documentElement.classList.add('dark')
      } else {
        document.documentElement.classList.remove('dark')
      }
      localStorage.setItem('theme', theme)
    } catch (e) {
      console.error('Failed to apply theme', e)
    }
  }, [theme])

  const toggleTheme = () => setTheme(t => (t === 'dark' ? 'light' : 'dark'))

  const forgetUser = () => {
    wasIn.current = false
    setIsAuthenticated(false)
    setUser(null)
  }
  const loggedOut = () => {
    // Together with the new path, so that the login page is not left again at once
    forgetUser()
    window.history.pushState({}, '', '/login')
    window.dispatchEvent(new PopStateEvent('popstate'))
  }

  const alerts = useAlerts(isAuthenticated && user ? user.id : null)

  let redirect: string | null = path === '/api-keys' ? '/scrap' : null // a bookmark from older versions
  if (authChecked && !isAuthenticated && PROTECTED_ROUTES.includes(route)) redirect = loginPath()
  if (authChecked && isAuthenticated && PUBLIC_ROUTES.includes(route)) {
    redirect = safePath(new URLSearchParams(window.location.search).get('next'))
  }
  useEffect(() => {
    if (!redirect) return
    window.history.replaceState({}, '', redirect) // replaced, or Back would lead here again
    window.dispatchEvent(new PopStateEvent('popstate'))
  }, [redirect])

  const isOpen = OPEN_ROUTES.includes(route)
  const main = usePageFocus(path, (authChecked || isOpen) && !redirect)
  const news = countOf(alerts.alerts)
  useEffect(() => {
    document.title = `${news ? `(${news}) ` : ''}${titleOf(route)} - ForensiScrape`
  }, [route, news])

  if (!authChecked && !isOpen) {
    if (updating !== null) return <Updating {...updating} />
    if (failure) return <ErrorPage error={failure} retrying />
    return (
      <div role="status" className="flex h-screen flex-col items-center justify-center gap-3 text-sm text-muted-foreground">
        <div className="motion-safe:animate-spin w-8 h-8 border-4 border-neutral-300 border-t-transparent rounded-full" />
        Loading…
      </div>
    )
  }

  return (
    <>
    {/* Over the page and not instead of it: what was typed must still be there afterwards */}
    {updating !== null && !isOpen && <Updating {...updating} overPage />}
    <div inert={updating !== null && !isOpen} className="flex h-screen [overflow-wrap:anywhere] bg-neutral-50 dark:bg-neutral-950 text-neutral-900 dark:text-neutral-50">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:absolute focus:left-3 focus:top-3 focus:z-20 focus:rounded-md focus:bg-background focus:px-3 focus:py-2 focus:text-sm"
        onClick={e => { e.preventDefault(); main.current?.focus() }}
      >
        Skip to content
      </a>

      {isAuthenticated && (
        <aside className="w-64 hidden lg:block">
          <Sidebar user={user} onLoggedOut={loggedOut} />
        </aside>
      )}

      <div className="min-w-0 flex-1 flex flex-col overflow-hidden">
        {isAuthenticated && (
          <Header
            route={route}
            user={user}
            alerts={alerts}
            onLoggedOut={loggedOut}
            theme={theme}
            onToggleTheme={toggleTheme}
          />
        )}

        {isAuthenticated && <AlertBanner {...alerts} />}

        <main ref={main} id="main" tabIndex={-1} className="flex-1 overflow-y-auto">
          <div className="max-w-6xl mx-auto px-3 py-8 sm:px-6">

            {/* The key gives each page a fresh start after another one crashed */}
            <ErrorBoundary key={route}>
            {!KNOWN_ROUTES.includes(route) && !redirect && <ErrorPage error={404} />}

            {/* ---------- PUBLIC ---------- */}
            {!isAuthenticated && route === 'login' && <Login onLogin={() => setLogins(n => n + 1)} />}
            {!isAuthenticated && route === 'register' && <Register />}
            {!isAuthenticated && route === 'dashboard' && <GuestHome />}

            <Suspense fallback={<p className="text-sm text-muted-foreground">Loading…</p>}>
              {route === 'docs' && <Docs />}
              {(route === 'policy' || route === 'privacy') && <Legal page={route} />}
            </Suspense>

            {route === 'setup' && <Setup user={user} onLoggedOut={forgetUser} />}

            {/* ---------- AUTHENTICATED ---------- */}
            {isAuthenticated && route === 'dashboard' && <Dashboard />}
            {isAuthenticated && route === 'scrap' && <Scrap />}
            {isAuthenticated && route === 'my-scraps' && <MyScraps />}
            {isAuthenticated && route === 'scrap-detail' && <ScrappedData />}
            {isAuthenticated && route === 'investigator' && <Investigator />}
            {isAuthenticated && route === 'profile' && <Profile />}
            {isAuthenticated && route === 'crawler' && (user?.role === 'admin' ? <Crawler /> : <ErrorPage error={403} />)}
            {isAuthenticated && route === 'agents' && (user?.role === 'admin' ? <Agents /> : <ErrorPage error={403} />)}
            {user && route === 'admin' && (user.role === 'admin' ? <Admin path={path} user={user} /> : <ErrorPage error={403} />)}
            </ErrorBoundary>
            {(!isAuthenticated || isOpen) && <Footer />}

          </div>
        </main>

      </div>
    </div>
    </>
  )
}
