const BASE = import.meta.env.VITE_API_URL || ''
const TIMEOUT_MS = 30000
const UPDATE_RETRY_MS = 3000

/** What the backend sends with an error status. The profile form gets one error for each field */
export type ErrorBody = { error?: string; errors?: string[] | Record<string, string>; data?: unknown; code?: string; reset_at?: number | null; failed?: boolean }

const NO_ANSWER = [0, 502, 504] // the last two come from the proxy

/** status is 0 when the server could not be reached at all */
export class ApiError extends Error {
  status: number
  data: ErrorBody | null
  /** A name for the few errors that need more than a message */
  code: string | undefined
  /** Every reason the server gave, or else the one message */
  reasons: string[]

  constructor(status: number, data: ErrorBody | null) {
    const list = Array.isArray(data?.errors) ? data.errors : []
    super(data?.error || list[0] || (NO_ANSWER.includes(status) ? 'Cannot reach the server. Check your connection, or try again in a moment' : `Server error (${status})`))
    this.status = status
    this.data = data
    this.code = data?.code
    this.reasons = list.length ? list : [this.message]
  }
}

/** Nothing answered: the app is not running, or the connection is gone */
export const isUnreachable = (error: unknown) => error instanceof ApiError && NO_ANSWER.includes(error.status)

type Listener = {
  /** A request got a 401: the session may have ended */
  unauthorized: () => void
  /** While the server updates its database, null once it answers again */
  updating: (state: UpdateState | null) => void
}
/** The server's text. `failed`: the update stopped, and only the operator can help */
export type UpdateState = { message: string; failed: boolean }
const NOBODY: Listener = { unauthorized: () => {}, updating: () => {} }
let listener = NOBODY

/** For App, which shows both on every page. Returns a function that ends it. */
export function listen(to: Listener) {
  listener = to
  return () => {
    listener = NOBODY
  }
}

/** During an update the server refuses requests before doing anything, so all of them can be repeated, a POST too. */
async function request(path: string, opts: RequestInit = {}, read = (res: Response): Promise<any> => res.json()) { // eslint-disable-line @typescript-eslint/no-explicit-any
  for (;;) {
    try {
      const data = await send(path, opts, read)
      listener.updating(null)
      return data
    } catch (e) {
      const error = e as ApiError
      if (error.status !== 503 || error.code !== 'updating') {
        listener.updating(null)
        if (error.status === 401) listener.unauthorized()
        throw e
      }
      listener.updating({ message: error.message, failed: error.data?.failed === true })
      await new Promise(resolve => setTimeout(resolve, UPDATE_RETRY_MS))
    }
  }
}

async function send(path: string, opts: RequestInit, read: (res: Response) => Promise<unknown>) {
  let res: Response
  try {
    res = await fetch(BASE + path, {
      credentials: 'include',
      headers: { 'Content-Type': 'application/json' },
      signal: AbortSignal.timeout(TIMEOUT_MS),
      ...opts,
    })
  } catch {
    throw new ApiError(0, null)
  }
  const data = await (res.ok ? read(res) : res.json()).catch(() => null)
  // Our backend always sends JSON. A bare 500 comes from the proxy: the backend is not running
  if (!res.ok) throw new ApiError(res.status === 500 && !data ? 502 : res.status, data)
  return data
}

/** Loads the file first and then saves it, so that an error is shown and never saved as if it were the file */
export async function saveFile(path: string, name: string) {
  const file: Blob | null = await request(path, {}, res => res.blob())
  if (!file) throw new ApiError(0, null)
  const link = document.createElement('a')
  link.href = URL.createObjectURL(file)
  link.download = name
  link.click()
  setTimeout(() => URL.revokeObjectURL(link.href), 60000) // the browser may still be reading it
}

export default {
  get: (p: string) => request(p),
  post: (p: string, body: unknown = {}) => request(p, { method: 'POST', body: JSON.stringify(body) }),
  put: (p: string, body: unknown) => request(p, { method: 'PUT', body: JSON.stringify(body) }),
  del: (p: string, body?: unknown) => request(p, { method: 'DELETE', ...(body !== undefined && { body: JSON.stringify(body) }) }),
}
