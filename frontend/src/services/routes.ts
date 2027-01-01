/** Names of the pages, for the header and the title of the browser tab. Never of a case, a saved page or a site: browsers store titles */
const TITLES: Record<string, string> = {
  login: 'Log in',
  register: 'Create account',
  setup: 'Choose a password',
  pages: 'Saved pages',
  cases: 'Cases',
  watches: 'Watches',
  chat: 'Chat',
  admin: 'Administration',
  profile: 'Your account',
  docs: 'Docs',
  policy: 'Acceptable use policy',
  privacy: 'Privacy',
}

/** Below /admin, in the order of the menu */
export const ADMIN_PAGES = {
  crawler: 'Crawler',
  agents: 'Agents',
  users: 'Users',
  pages: 'Hidden pages',
  holds: 'Cases on hold',
  settings: 'Settings',
  log: 'Log',
} as const
export type AdminPage = keyof typeof ADMIN_PAGES

const has = <T extends object>(object: T, key: string): key is string & keyof T => Object.hasOwn(object, key)
export const isAdminPage = (name: string): name is AdminPage => has(ADMIN_PAGES, name)
const partsOf = (path: string) => path.replace(/^\//, '').split('/')

export function titleOf(path: string) {
  const [route, name = ''] = partsOf(path)
  if (route === 'pages' && /^\d+$/.test(name)) return `Page ${name}`
  if (route === 'cases' && /^\d+$/.test(name)) return `Case ${name}`
  if (route === 'admin' && isAdminPage(name)) return ADMIN_PAGES[name]
  return has(TITLES, route) ? TITLES[route] : 'Page not found'
}

const GUIDES: Record<string, string> = { pages: 'using/scraping', page: 'using/results', cases: 'using/cases', watches: 'using/cases', chat: 'using/chat' }
const ADMIN_GUIDES: Record<AdminPage, string> = {
  crawler: 'admin/crawler', agents: 'admin/agents', users: 'admin/users', pages: 'admin/hidden-pages', holds: 'admin/hidden-pages', settings: 'admin/settings', log: 'admin/maintenance',
}
/** The guide for the page that is open */
export function guideOf(path: string) {
  const [route, name = ''] = partsOf(path)
  const guide = route === 'admin' ? (isAdminPage(name) ? ADMIN_GUIDES[name] : undefined) : GUIDES[route === 'pages' && name ? 'page' : route]
  return guide ? `/docs/${guide}` : '/docs'
}

/** The number behind /cases/ or /chat/, or null */
export function numberIn(path: string, route: string) {
  const found = new RegExp(`^/${route}/(\\d{1,15})$`).exec(path)
  return found ? Number(found[1]) : null
}

/**
 * Where a page is now that had another address in an older version, for bookmarks. null: it was not moved.
 * `path` and `search` as in window.location
 */
export function movedTo(path: string, search = ''): string | null {
  const query = new URLSearchParams(search)
  const [route, ...rest] = partsOf(path)
  const only = (name: string, to: string) => (query.get(name) ? `${to}?${new URLSearchParams({ [name]: query.get(name)! })}` : to)
  switch (route) {
    case '':
    case 'dashboard':
    case 'my-scraps':
    case 'api-keys':
      return '/pages'
    case 'scrap':
      return only('url', '/pages')
    case 'scrap-detail':
      return `/pages/${rest.join('/')}`
    case 'investigator':
      if (query.get('tab') === 'watches') return '/watches'
      return /^\d{1,15}$/.test(query.get('chat') ?? '') ? `/chat/${query.get('chat')}` : only('ask', '/chat')
    case 'crawler':
      return `/admin/crawler${search}`
    case 'agents':
      return '/admin/agents'
    case 'admin':
      if (rest.length === 0 || (rest.length === 1 && !rest[0])) return '/admin/users'
      if (rest[0] === 'requests') return '/admin/crawler/requests'
      return rest[0] === 'cases' ? '/admin/holds' : null
    default:
      return null
  }
}
