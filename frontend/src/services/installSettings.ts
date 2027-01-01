import type { About } from './about'
import api, { ApiError } from './api'
import type { LimitName, LimitValue } from './limits'

/** What an administrator can change in the panel. Later settings are added here, not to About */
export type Settings = About & Record<LimitName, LimitValue> & {
  /** Onion sites are opened only when the abuse list is loaded */
  require_blocklist: boolean
  /** The stop terms of the crawler apply to scrapes of users too */
  stop_terms_for_users: boolean
  /** The agent @linking may compare two forum accounts */
  account_comparison: boolean
  /** Who may scrape from the chat, and ask for a crawl there */
  chat_scrape: WhoMay
  chat_crawl: WhoMay
  /** The most pages a user may ask for in one crawl request */
  chat_crawl_pages: number
  /** Set on the server and only shown. It is refused if it is sent back */
  active_scrapes_ceiling: number
  /** When the deletion of old pages starts, in seconds since 1970. Read only as well */
  keep_pages_from: number | null
}

export type WhoMay = 'off' | 'admins' | 'everyone'

export const getSettings = async (): Promise<Settings> => (await api.get('/api/admin/settings')).data
/** Returns all settings as they are saved, without spaces around the texts */
export const saveSettings = async (changes: Partial<Settings> & { confirm_retention?: true }): Promise<Settings> => (await api.put('/api/admin/settings', changes)).data

/** How much a shorter period would delete now. null: that period is not being changed */
export type Shorter = { logs: number | null; pages: number | null }
/** If saving was refused because a period deletes data that is kept so far. Nothing was saved then */
export function shorterPeriod(error: unknown): Shorter | null {
  if (!(error instanceof ApiError) || error.code !== 'confirm_retention') return null
  const { logs = null, pages = null } = error.data as Partial<Shorter>
  return { logs, pages }
}

const READ_ONLY = ['active_scrapes_ceiling', 'keep_pages_from']

/** Only what differs, so that a change by another administrator in the meantime is not undone */
export const changesOf = <T extends object>(saved: T, draft: T) =>
  Object.fromEntries(Object.entries(draft).filter(([name, value]) => saved[name as keyof T] !== value && !READ_ONLY.includes(name))) as Partial<T>

export const PUBLIC_NOTE = 'Anyone who can open the login page can read this.'
