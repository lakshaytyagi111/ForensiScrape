import { useEffect, useRef } from 'react'
import { isThisComputer, setupLink } from '../services/accounts'
import CopyButton from './CopyButton'
import { Button } from './ui/button'
import { Card, CardContent } from './ui/card'
import { Input } from './ui/input'

export type NewLink = { id: number; username: string; token: string; expires_at: number }

/** The only time this link can be seen: the server keeps just a hash of it */
export default function SetupLinkCard({ link, onDone }: { link: NewLink; onDone: () => void }) {
  const heading = useRef<HTMLHeadingElement>(null)
  useEffect(() => heading.current?.focus(), [])
  const address = setupLink(window.location.origin, link.token)
  return (
    <Card className="border-yellow-500">
      <CardContent className="space-y-3 p-5 text-sm">
        <h2 ref={heading} tabIndex={-1} className="text-lg font-semibold outline-none">Setup link for {link.username}</h2>
        <p><strong>Copy it now. It is shown only this once.</strong> If it gets lost, make a new one.</p>
        <div className="flex gap-2">
          <Input readOnly aria-label={`Setup link for ${link.username}`} className="min-w-0 font-mono" value={address} onFocus={e => e.target.select()} />
          <CopyButton value={address} label="Copy link" />
        </div>
        {isThisComputer(window.location.hostname) && (
          <p role="note">
            This link opens only on this computer, because you use the app at <strong>{window.location.hostname}</strong>. For someone at another
            computer, open the app at the address they use, and make the link there.
          </p>
        )}
        <div>
          <p>Tell {link.username}:</p>
          <ul className="ml-5 list-disc">
            <li>Open the link and choose a password. Then log in as <strong>{link.username}</strong>.</li>
            <li>It works once, for 72 hours: until {new Date(link.expires_at * 1000).toLocaleString()}.</li>
          </ul>
        </div>
        <p className="text-muted-foreground">Send it only to this person and in a way you trust. Whoever opens it first can choose the password.</p>
        <Button size="sm" variant="secondary" onClick={onDone}>Done, hide the link</Button>
      </CardContent>
    </Card>
  )
}
