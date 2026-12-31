let unsaved: { question: string; href: string; pathname: string } | null = null

/** For something that can still fail, such as a logout: call forgetUnsaved() once it worked */
export const confirmLeaving = () => !unsaved || window.confirm(unsaved.question)

export function forgetUnsaved() {
  unsaved = null
}

/** May the user leave what is open now? Asks only if something is unsaved, and only once. */
export function mayLeave() {
  if (!confirmLeaving()) return false
  forgetUnsaved()
  return true
}

/** For the router, when the address has already changed. Puts it back if the user stays. */
export function mayOpenNewAddress() {
  if (!unsaved || window.location.pathname === unsaved.pathname) return true
  const { href } = unsaved
  if (mayLeave()) return true
  window.history.pushState({}, '', href)
  return false
}

/** Ask `question` before another page opens, until the returned function is called */
export function askBeforeLeaving(question: string) {
  const { href, pathname } = window.location
  unsaved = { question, href, pathname }
  const onUnload = (e: BeforeUnloadEvent) => {
    if (unsaved) e.preventDefault() // the browser asks in its own words
  }
  window.addEventListener('beforeunload', onUnload)
  return () => {
    unsaved = null
    window.removeEventListener('beforeunload', onUnload)
  }
}
