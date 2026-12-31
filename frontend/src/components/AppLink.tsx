import type { AnchorHTMLAttributes, MouseEvent } from 'react'

/** A link to another page of this app, without loading the app again */
export default function AppLink({ href, onClick, ...rest }: AnchorHTMLAttributes<HTMLAnchorElement> & { href: string }) {
  const open = (e: MouseEvent<HTMLAnchorElement>) => {
    onClick?.(e)
    if (e.defaultPrevented || e.ctrlKey || e.metaKey || e.shiftKey) return // new tab or window
    e.preventDefault()
    window.history.pushState({}, '', href)
    window.dispatchEvent(new PopStateEvent('popstate'))
  }
  return <a {...rest} href={href} onClick={open} />
}
