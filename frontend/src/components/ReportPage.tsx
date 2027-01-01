import { useEffect, useRef, useState } from 'react'
import { refreshAlerts } from '../services/alerts'
import api, { ApiError } from '../services/api'
import { refusal } from '../services/limits'
import AppLink from './AppLink'
import ConfirmDialog from './ConfirmDialog'
import { Button } from './ui/button'

/** `hidden`: by this report. `gone`: it was not available any more */
export type Reported = 'hidden' | 'gone'

/** Place it in a wrapping flex row. After onHidden the caller must not show anything of the page any more */
export default function ReportPage({ id, url, onHidden }: { id: number; url: string; onHidden: (how: Reported) => void }) {
  const [open, setOpen] = useState(false)
  const [message, setMessage] = useState('')

  const report = async () => {
    try {
      const { state } = (await api.post(`/api/scrap/report/${id}/${encodeURIComponent(url)}`)).data
      refreshAlerts() // administrators have one more decision to make
      if (state === 'hidden') return onHidden('hidden')
      setMessage('An administrator already checked this page and decided to keep it. It stays visible. If you disagree, talk to an administrator.')
      setOpen(false)
    } catch (e) {
      if (e instanceof ApiError && e.status === 404) return onHidden('gone')
      if (e instanceof ApiError && e.status === 429) throw new Error(`${refusal(e)}. If this page must disappear now, tell an administrator.`, { cause: e })
      throw e
    }
  }
  return (
    <>
      <Button size="sm" variant="outline" onClick={() => { setMessage(''); setOpen(true) }}>Report this page</Button>
      <p role="status" className="order-last basis-full text-sm empty:hidden">{message}</p>
      {open && (
        <ConfirmDialog title="Report and hide this page?" action="Report and hide" busyText="Hiding…" destructive onConfirm={report} onClose={() => setOpen(false)}>
          <p>
            The page is hidden at once for everyone, you included. An administrator then decides whether it stays hidden. Only an administrator
            can show it again.
          </p>
          <p>
            If it shows abuse of children: do not open it again, copy it or pass it on. The{' '}
            <a className="underline" href="/policy" target="_blank" rel="noopener">acceptable use policy</a> says whom to tell. It opens in a new tab.
          </p>
        </ConfirmDialog>
      )}
    </>
  )
}

/** Instead of the whole page, so that nothing of it stays on the screen */
export function PageHidden({ how }: { how: Reported }) {
  const heading = useRef<HTMLHeadingElement>(null)
  useEffect(() => heading.current?.focus(), [])
  return (
    <div className="flex min-h-[50vh] flex-col items-center justify-center gap-4 text-center">
      <h1 ref={heading} tabIndex={-1} className="text-2xl font-semibold outline-none">
        {how === 'hidden' ? 'This page is hidden now' : 'This page is not available any more'}
      </h1>
      <p className="text-sm text-muted-foreground">{how === 'hidden' ? 'Thank you. An administrator will check it.' : 'It may be hidden already.'}</p>
      <Button asChild><AppLink href="/pages">Go to your saved pages</AppLink></Button>
    </div>
  )
}
