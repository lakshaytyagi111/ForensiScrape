const TITLES: Record<string, string> = {
  dashboard: 'Dashboard',
  login: 'Log in',
  register: 'Create account',
  setup: 'Choose a password',
  scrap: 'Start Scrap',
  'my-scraps': 'My Scraps',
  'scrap-detail': 'Scrap Details',
  profile: 'Profile',
  'api-keys': 'API Keys',
  crawler: 'Crawler',
  agents: 'Agents',
  admin: 'Administration',
  investigator: 'Investigation chat',
  docs: 'Docs',
  policy: 'Acceptable use policy',
  privacy: 'Privacy',
}

export const titleOf = (route: string) => (Object.hasOwn(TITLES, route) ? TITLES[route] : 'Page not found')
