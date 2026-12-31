import type { About } from './about'
import api from './api'

/** What an administrator can change in the panel. Later settings are added here, not to About */
export type Settings = About

export const getSettings = async (): Promise<Settings> => (await api.get('/api/admin/settings')).data
/** Returns all settings as they are saved, without spaces around the texts */
export const saveSettings = async (changes: Partial<Settings>): Promise<Settings> => (await api.put('/api/admin/settings', changes)).data

/** Only what differs, so that a change by another administrator in the meantime is not undone */
export const changesOf = (saved: Settings, draft: Settings) =>
  Object.fromEntries(Object.entries(draft).filter(([name, value]) => saved[name as keyof Settings] !== value)) as Partial<Settings>

export const PUBLIC_NOTE = 'Anyone who can open the login page can read this.'
