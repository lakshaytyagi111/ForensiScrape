import { useEffect, useState } from 'react'
import { followAlerts, type Alerts } from '../services/alerts'
import { isUnreachable } from '../services/api'

const TOR_BACK_MS = 10000

type State = { user: number | null; alerts: Alerts | null; error: unknown; torBack: boolean }
const NOTHING: State = { user: null, alerts: null, error: null, torBack: false }
const torIsDown = (alerts: Alerts | null) => Boolean(alerts?.system.some(problem => problem.key === 'tor_down'))

/** The alerts of the logged-in user, null without one. A failed request keeps the last ones. */
export function useAlerts(user: number | null) {
  const [state, setState] = useState(NOTHING)

  useEffect(() => {
    if (user === null) return
    const stop = followAlerts(
      alerts => setState(old => {
        const before = old.user === user ? old : NOTHING
        const torBack = !torIsDown(alerts) && (before.torBack || torIsDown(before.alerts))
        return { user, alerts, error: null, torBack }
      }),
      error => setState(old => ({ ...(old.user === user ? old : NOTHING), user, error })),
    )
    return () => {
      stop()
      setState(NOTHING)
    }
  }, [user])

  const { torBack } = state
  useEffect(() => {
    if (!torBack) return
    const timer = setTimeout(() => setState(old => ({ ...old, torBack: false })), TOR_BACK_MS)
    return () => clearTimeout(timer)
  }, [torBack])

  const { alerts, error } = state.user === user ? state : NOTHING
  return { alerts, error, unreachable: isUnreachable(error), torBack: torBack && state.user === user }
}
