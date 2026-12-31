import api, { ApiError } from './api'

export type LimitName = 'scrapes_per_hour' | 'scrapes_per_day' | 'active_scrapes' | 'questions_per_day'
export type LimitValue = number | 'unlimited'
/** What is set for one user. Can be sent back as it is */
export type OwnLimit = LimitValue | 'default'

/** One row of GET /limits. In the list of users `reset_at` is missing */
export type Usage = {
  name: LimitName
  /** What applies. For active_scrapes never more than the server allows */
  limit: LimitValue
  used: number
  own: OwnLimit
  /** Seconds since 1970, only for a limit that is reached. Nobody knows when a scrape ends, so it can stay null */
  reset_at?: number | null
}

/** In the order of the forms. `max` is what the server accepts */
export const LIMITS: Record<LimitName, { label: string; max: number; used: string }> = {
  scrapes_per_hour: { label: 'Scrapes an hour', max: 10000, used: 'scrapes in the last hour' },
  scrapes_per_day: { label: 'Scrapes a day', max: 100000, used: 'scrapes today' },
  active_scrapes: { label: 'Scrapes at the same time', max: 1000, used: 'scrapes waiting or running' },
  questions_per_day: { label: 'Questions a day', max: 100000, used: 'questions today' },
}
export const LIMIT_NAMES = Object.keys(LIMITS) as LimitName[]
export const SCRAPE_LIMITS = LIMIT_NAMES.filter(name => name !== 'questions_per_day')

export const getLimits = async (): Promise<Usage[]> => (await api.get('/api/limits')).data

/** In local time, and rounded up: at the minute that is shown it must be free */
export function freeAgain(seconds: number, now = new Date()) {
  const at = new Date(Math.ceil(seconds / 60) * 60000)
  const time = at.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
  return at.toDateString() === now.toDateString() ? time : `${at.toLocaleDateString()}, ${time}`
}

/** For a scrape or a question that was refused: the reason, and for a limit when it is free again */
export function refusal(error: unknown, now = new Date()) {
  const { message } = error as Error
  if (!(error instanceof ApiError) || !error.code?.startsWith('limit_')) return message
  const at = error.data?.reset_at
  return typeof at === 'number' ? `${message}. You can go on at ${freeAgain(at, now)}` : message
}

export function usageText({ name, limit, used, reset_at }: Usage, now = new Date()) {
  const { used: what } = LIMITS[name]
  if (limit === 'unlimited') return `${used} ${what}, no limit`
  if (limit === 0) return `${LIMITS[name].label}: none allowed`
  return `${used} of ${limit} ${what}${reset_at ? `, free again at ${freeAgain(reset_at, now)}` : ''}`
}

export const valueText = (value: OwnLimit) => (value === 0 ? 'none allowed' : typeof value === 'number' ? value.toLocaleString() : value)

/** A limit while it is edited. `text` is what stands in the number field */
export type LimitDraft = { choice: 'default' | 'number' | 'unlimited' | 'none'; text: string }

export function toDraft(value: OwnLimit): LimitDraft {
  if (value === 0) return { choice: 'none', text: '' }
  return typeof value === 'number' ? { choice: 'number', text: String(value) } : { choice: value, text: '' }
}

/** NaN while the number is missing. The form does not send that */
export function fromDraft({ choice, text }: LimitDraft): OwnLimit {
  if (choice === 'none') return 0
  return choice === 'number' ? (text.trim() ? Number(text) : NaN) : choice
}

export type OwnLimits = Record<LimitName, OwnLimit>
export type LimitDrafts = Record<LimitName, LimitDraft>
const each = <T>(make: (name: LimitName) => T) => Object.fromEntries(LIMIT_NAMES.map(name => [name, make(name)])) as Record<LimitName, T>

export const draftsOf = (values: OwnLimits): LimitDrafts => each(name => toDraft(values[name]))
export const valuesOf = (drafts: LimitDrafts) => each(name => fromDraft(drafts[name]))
export const ownOf = (limits: Usage[]) => each(name => limits.find(limit => limit.name === name)?.own ?? 'default')

/** Give only what differs, so that another administrator's change is not undone */
export const saveOwnLimits = async (user: number, changes: Partial<OwnLimits>) => {
  await api.put(`/api/admin/users/${user}/limits`, changes)
}
