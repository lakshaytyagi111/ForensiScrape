import api, { ApiError } from './api'

/** What goes with the user. The pages stay, without the name */
export type UserDeletion = { username: string; cases: number; chats: number; pages: number }

/** Without `confirm` this only asks what would be deleted. With the username the deletion starts, or the server asks again */
export async function deleteUser(id: number, confirm?: string): Promise<UserDeletion | null> {
  try {
    await api.del(`/api/admin/users/${id}`, confirm === undefined ? {} : { confirm })
    return null
  } catch (e) {
    const body = e instanceof ApiError && e.status === 409 && e.code === 'confirm' ? (e.data as Partial<UserDeletion>) : null
    if (typeof body?.username !== 'string') throw e
    return { username: body.username, cases: body.cases ?? 0, chats: body.chats ?? 0, pages: body.pages ?? 0 }
  }
}
