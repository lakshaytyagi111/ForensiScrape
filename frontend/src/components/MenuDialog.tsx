import { useEffect, useRef } from 'react'
import { Menu, X } from 'lucide-react'
import type { UserInfo } from '../services/types'
import Sidebar from './Sidebar'

/** The sidebar for small screens. It stays closable if the window grows while it is open. */
export default function MenuDialog({ user, onLoggedOut }: { user: UserInfo | null; onLoggedOut: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null)
  const button = useRef<HTMLButtonElement>(null)
  const openedAt = useRef('')

  useEffect(() => {
    // Every link of the app sends this event, also one to the page that is already open
    const close = () => dialog.current?.close()
    window.addEventListener('popstate', close)
    return () => window.removeEventListener('popstate', close)
  }, [])

  return (
    <>
      <button
        ref={button}
        onClick={() => { openedAt.current = window.location.pathname; dialog.current?.showModal() }}
        className="lg:hidden p-1 hover:bg-neutral-100 dark:hover:bg-neutral-800 rounded-md"
        aria-label="Open menu"
        aria-haspopup="dialog"
      >
        <Menu className="w-5 h-5 text-neutral-600 dark:text-neutral-400" />
      </button>
      <dialog
        ref={dialog}
        aria-label="Menu"
        // On another page the focus belongs to its heading
        onClose={() => { if (window.location.pathname === openedAt.current) button.current?.focus() }}
        onClick={e => { if (e.target === e.currentTarget) e.currentTarget.close() }} // the area beside it
        className="m-0 h-dvh max-h-none w-72 max-w-[85vw] bg-neutral-50 text-neutral-900 backdrop:bg-black/50 dark:bg-neutral-950 dark:text-neutral-50"
      >
        <button
          onClick={() => dialog.current?.close()}
          className="absolute right-2 top-3 p-1 hover:bg-neutral-100 dark:hover:bg-neutral-800 rounded-md"
          aria-label="Close menu"
        >
          <X className="w-5 h-5" />
        </button>
        <Sidebar user={user} onLoggedOut={onLoggedOut} />
      </dialog>
    </>
  )
}
