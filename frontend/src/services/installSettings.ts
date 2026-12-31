import type { About } from './about'
import api from './api'
import type { LimitName, LimitValue } from './limits'

/** What an administrator can change in the panel. Later settings are added here, not to About */
export type Settings = About & Record<LimitName, LimitValue> & {
  /** Onion sites are opened only when the abuse list is loaded */
  require_blocklist: boolean
  /** The stop terms of the crawler apply to scrapes of users too */
  stop_terms_for_users: boolean
  /** The agent @linking may compare two forum accounts */
  account_comparison: boolean
  /** Set on the server and only shown. It is refused if it is sent back */
  active_scrapes_ceiling: number
}

export const getSettings = async (): Promise<Settings> => (await api.get('/api/admin/settings')).data
/** Returns all settings as they are saved, without spaces around the texts */
export const saveSettings = async (changes: Partial<Settings>): Promise<Settings> => (await api.put('/api/admin/settings', changes)).data

/** Only what differs, so that a change by another administrator in the meantime is not undone */
export const changesOf = <T extends object>(saved: T, draft: T) =>
  Object.fromEntries(Object.entries(draft).filter(([name, value]) => saved[name as keyof T] !== value && name !== 'active_scrapes_ceiling')) as Partial<T>

export const PUBLIC_NOTE = 'Anyone who can open the login page can read this.'
