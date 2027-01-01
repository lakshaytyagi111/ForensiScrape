import api, { ApiError } from './api'

/** A row of GET /admin/removed. Times are seconds since 1970. The server never sends a title, an address or content */
export type RemovedPage = {
  id: number
  /** kept: an administrator checked it, and everybody can see it */
  state: 'hidden' | 'kept' | 'deleting' | 'deleted'
  reason: string
  /** null once the page is deleted */
  host: string | null
  hidden_by: string | null
  hidden_at: number
  decided_by: string | null
  decided_at: number | null
  /** A case on hold uses it, so it cannot be deleted */
  on_hold: boolean
  /** The numbers of these cases */
  hold_cases: number[]
}
type Answer = { pages: RemovedPage[]; more: boolean; waiting: number }

export const FILTERS = { waiting: 'To decide', hidden: 'Stay hidden', kept: 'Shown again', deleting: 'Being deleted', deleted: 'Deleted' }
export type Filter = keyof typeof FILTERS
export const PER_PAGE = 50

/** Somebody reported it, and no administrator has decided */
export const isWaiting = (page: RemovedPage) => page.state === 'hidden' && page.reason === 'report' && page.decided_at === null

const ask = async (state: string, offset: number): Promise<Answer> => (await api.get(`/api/admin/removed?state=${state}&offset=${offset}`)).data

/** The server has one state for both kinds of hidden pages, but lists those that wait first and counts them */
export async function getRemoved(filter: Filter, start: number): Promise<Answer> {
  if (filter === 'waiting') {
    const answer = await ask('hidden', start)
    const pages = answer.pages.filter(isWaiting)
    return { ...answer, pages, more: answer.waiting > start + PER_PAGE }
  }
  if (filter !== 'hidden') return ask(filter, start)
  const { waiting } = await ask('hidden', 0)
  const answer = await ask('hidden', waiting + start)
  return { ...answer, pages: answer.pages.filter(page => !isWaiting(page)) }
}

export function reasonText({ reason, hidden_by }: RemovedPage) {
  if (reason === 'report') return hidden_by ? `Reported by ${hidden_by}` : 'Reported'
  if (reason === 'admin') return `Hidden by ${hidden_by ?? 'an administrator'}`
  if (reason === 'blocked_site') return 'Its site is blocked'
  return reason === 'blocklist' ? 'Its site is on the abuse list' : reason
}

/** What an administrator decided, without the time. Empty if nobody did */
export function decisionText({ state, reason, decided_by }: RemovedPage) {
  const by = decided_by ? ` by ${decided_by}` : ''
  if (state === 'deleting' || state === 'deleted') return `Deletion ordered${by}`
  if (!decided_by || (state === 'hidden' && reason === 'admin')) return '' // reasonText has said it
  return state === 'kept' ? `Shown again${by}` : `Kept hidden${by}`
}

/**
 * Hide pages, or decide that they stay hidden. The server refuses it if one of them is not in the state that was on the screen.
 * Returns the number of pages, copies included.
 */
export const hidePages = async (pages: RemovedPage[]): Promise<number> => (await api.post('/api/admin/removed/hide', {
  ids: pages.map(page => page.id),
  seen: Object.fromEntries(pages.map(page => [page.id, page.state])),
})).data.changed

/** Why a page cannot be shown again */
export const notRestoredText = (id: number, reason: string | undefined) => reason === 'blocklist'
  ? `Page ${id} cannot be shown: its site is on the abuse list.`
  : `Page ${id} cannot be shown: its site is blocked. Unblock the site on the Crawler page first.`

export const pagesText = (n: number) => (n === 1 ? '1 page' : `${n.toLocaleString()} pages`)

/** After a decision. `changed` counts copies and other saved versions too, which are decided together with a page */
export function changedText(ids: number[], changed: number, one: string, many: string) {
  const more = changed - ids.length
  const first = ids.length === 1 ? `Page ${ids[0]} ${one}.` : `${pagesText(Math.min(changed, ids.length))} ${many}.`
  return more > 0 ? `${first} The same applies to ${more} ${more === 1 ? 'copy or other version' : 'copies and other versions'} of ${ids.length === 1 ? 'it' : 'them'}.` : first
}

/** The server's number of pages that really go, copies and other versions included, and which stay because of a hold */
export type Deletion = { pages: number; held: number[] }

/** Without `confirm` this only asks for the number. With it the pages are deleted, or the number has changed and nothing was */
export async function deletePages(ids: number[], confirm?: number): Promise<{ deleting: number } | { ask: Deletion }> {
  try {
    return (await api.post('/api/admin/removed/delete', confirm === undefined ? { ids } : { ids, confirm })).data
  } catch (e) {
    const body = e instanceof ApiError && e.status === 409 && e.code === 'confirm' ? (e.data as Partial<Deletion>) : null
    if (typeof body?.pages !== 'number') throw e
    return { ask: { pages: body.pages, held: body.held ?? [] } }
  }
}
