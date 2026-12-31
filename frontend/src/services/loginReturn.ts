const HOME = '/dashboard'

/** The page to open after login. It comes from the address bar, so only a path of this app is accepted. */
export function safePath(path: string | null) {
  if (!path || !isPath(path)) return HOME
  const url = new URL(path, 'http://app')
  const clean = url.pathname + url.search // "/.//host" becomes "//host" here, so check again
  if (url.origin !== 'http://app' || !isPath(clean)) return HOME
  return /^\/(login|register|setup)?(\/|\?|$)/.test(clean) ? HOME : clean
}

const isPath = (path: string) => /^\/(?!\/)/.test(path) && !/[\\\p{Cc}]/u.test(path)

/** The login page, which leads back to `path` */
export const loginPath = (path = window.location.pathname + window.location.search) => `/login?next=${encodeURIComponent(path)}`
