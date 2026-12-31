import { useEffect } from 'react'

/**
 * For a page that reads a parameter of its address when it opens. A link to the page that is already open does not
 * open it again, so `apply` gets the new value.
 */
export function useNewQuery(name: string, apply: (value: string) => void) {
  useEffect(() => {
    const page = window.location.pathname
    const follow = () => {
      const value = new URLSearchParams(window.location.search).get(name)
      if (window.location.pathname === page && value !== null) apply(value)
    }
    window.addEventListener('popstate', follow)
    return () => window.removeEventListener('popstate', follow)
  }, [name, apply])
}
