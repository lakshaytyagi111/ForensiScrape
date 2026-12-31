import type { ReactNode } from 'react'
import { useLoad } from '../hooks/useLoad'
import api from '../services/api'
import { getSettings } from '../services/installSettings'
import AppLink from './AppLink'
import LoadFailed from './LoadFailed'
import { Card, CardContent } from './ui/card'

type List = { loaded: boolean; required: boolean }

// Both answers are for administrators only
const getList = async (): Promise<List> => {
  const [crawler, settings] = await Promise.all([api.get('/api/admin/crawler'), getSettings()])
  return { loaded: crawler.data.blocklist.entries > 0, required: settings.require_blocklist }
}

/** What to do first in a new installation. Nothing is stored: it disappears when the list is loaded and a page is saved */
export default function FirstSteps({ isAdmin, hasPages }: { isAdmin: boolean; hasPages: boolean }) {
  return isAdmin ? <ForAdmin hasPages={hasPages} /> : !hasPages && <Steps><SavePage done={false} /></Steps>
}

function ForAdmin({ hasPages }: { hasPages: boolean }) {
  const { data: list, error, reload } = useLoad(getList)
  if (error !== null) return <Steps><LoadFailed what="the state of the abuse list" error={error} onRetry={reload} /></Steps>
  if (!list || (list.loaded && hasPages)) return null
  return (
    <Steps>
      <ol className="list-decimal space-y-2 pl-5">
        <li>
          Load the abuse list. {list.loaded ? <Done /> : (
            <>
              {list.required ? 'Until then, onion sites are not opened.' : 'Until then, known abuse sites are not blocked.'}{' '}
              <AppLink className="underline" href="/crawler">Open the crawler page</AppLink>
            </>
          )}
        </li>
        <li><SavePage done={hasPages} /></li>
        <li>
          Optional: add other people (<AppLink className="underline" href="/admin/users">Users</AppLink>), switch on the
          chat (<AppLink className="underline" href="/agents">Agents</AppLink>)
        </li>
      </ol>
    </Steps>
  )
}

const Steps = ({ children }: { children: ReactNode }) => (
  <Card>
    <CardContent className="space-y-3 p-6 text-sm">
      <h2 className="text-base font-semibold">First steps</h2>
      {children}
    </CardContent>
  </Card>
)
const Done = () => <strong>Done</strong>
const SavePage = ({ done }: { done: boolean }) => (
  <>Save your first page. {done ? <Done /> : <AppLink className="underline" href="/scrap">Save a page</AppLink>}</>
)
