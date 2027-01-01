import { useEffect, useState } from 'react'

/** The part of the address after "?", also when only that changes. App follows the path alone */
export function useAddressQuery() {
  const [search, setSearch] = useState(() => window.location.search)
  useEffect(() => {
    const follow = () => setSearch(window.location.search)
    window.addEventListener('popstate', follow)
    return () => window.removeEventListener('popstate', follow)
  }, [])
  return new URLSearchParams(search)
}
