import { useEffect, useRef } from 'react'

/**
 * After a change of page: start at its top and move the focus to its heading, so that keyboards and
 * screen readers follow. Not on the first load. `ready` is false while the page to show is not decided.
 */
export function usePageFocus(path: string, ready: boolean) {
  const main = useRef<HTMLElement>(null)
  const shown = useRef<string | null>(null)

  useEffect(() => {
    if (!ready) return
    const before = shown.current
    shown.current = path
    if (before === null || before === path || !main.current) return
    return start(main.current)
  }, [path, ready])

  return main
}

function start(main: HTMLElement) {
  main.scrollTop = 0
  if (focusHeading(main)) return
  main.focus({ preventScroll: true })
  // The heading comes with the data. Leave the focus alone if the user moved it meanwhile
  const observer = new MutationObserver(() => {
    if (document.activeElement !== main || focusHeading(main)) observer.disconnect()
  })
  observer.observe(main, { childList: true, subtree: true })
  return () => observer.disconnect()
}

function focusHeading(main: HTMLElement) {
  const heading = main.querySelector('h1')
  if (!heading) return false
  heading.tabIndex = -1
  heading.focus({ preventScroll: true })
  return true
}
