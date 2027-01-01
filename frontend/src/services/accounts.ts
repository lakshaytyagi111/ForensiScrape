import type { Usage } from './limits'

/** One row of /admin/users */
export type Account = {
  id: number
  username: string
  email: string | null
  role: string
  is_active: boolean
  has_password: boolean
  /** An administrator deleted it. It disappears once its pages are handed over, and nothing can be changed any more */
  deleting: boolean
  /** Can lie in the past: an unused link stays in the list */
  link_expires_at: number | null
  created_at: number
  limits: Usage[]
}

/** What an administrator should know about the login of this account. `until`: seconds since 1970 */
export function loginState(a: Account, now = Date.now() / 1000): { text: string; until?: number } | null {
  if (a.deleting) return { text: 'Being deleted. This cannot be stopped' }
  if (!a.is_active) return { text: 'Deactivated' }
  const link = a.link_expires_at
  if (a.has_password) return link !== null && link > now ? { text: 'Unused setup link until', until: link } : null
  if (link === null) return { text: 'No password yet. Make a setup link' }
  return link > now ? { text: 'No password yet. Setup link until', until: link } : { text: 'No password yet. Link expired' }
}

/** `LEA` exists in older installations. It is shown and kept, but nobody can get it here */
export const ROLES: Record<string, string> = { user: 'User', admin: 'Administrator', LEA: 'LEA (older role)' }

const ADMINS_CAN = 'Administrators manage users, settings, the crawler and the agents, and can take the role from you as well.'

/** Asked before a change with consequences */
export const QUESTIONS = {
  addAdmin: (name: string) => `Add ${name} as an administrator? ${ADMINS_CAN}`,
  makeAdmin: (a: Account) =>
    `Make ${a.username} an administrator? ${ADMINS_CAN}${a.role === 'user' ? '' : ` The role ${a.role} is lost and cannot be given back here.`}`,
  removeAdmin: (a: Account) => `Take the administrator role from ${a.username}? This works at once. The account stays, as a normal user.`,
  deactivate: (a: Account) =>
    `Deactivate ${a.username}? All their sessions end now, they cannot log in, and an unused setup link stops working. ` +
    'Their pages, chats and cases stay, and you can activate the account again.',
  newLink: (a: Account) => a.has_password
    ? `Make a new setup link for ${a.username}? Their password and all their sessions end now, not when the link is used. ` +
      'They can only log in again after choosing a new password with the link.'
    : `Make a new setup link for ${a.username}? An earlier link stops working.`,
  endSessions: (a: Account) =>
    `End all sessions of ${a.username}? They are logged out everywhere and lose text they have not saved. They can log in again with their password.`,
}

/** The backend sends only the token. It stands behind #, which browsers never send to a server */
export const setupLink = (origin: string, token: string) => `${origin}/setup#${token}`

/** A link made at such an address opens only on this computer */
export const isThisComputer = (hostname: string) => /^(localhost|127(\.\d+){3}|\[::1\]|.+\.localhost)$/i.test(hostname)
