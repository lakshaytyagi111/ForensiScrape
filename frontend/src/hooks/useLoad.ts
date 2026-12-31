import { useCallback, useEffect, useRef, useState } from 'react'

type State<T> = { load: () => Promise<T>; data: T | null; error: unknown }

/**
 * Loads data now, again every `every` ms, and on reload(). Give `load` through useCallback: another
 * `load` means another question, so its data is null until its own answer. A failed repeat keeps the data.
 */
export function useLoad<T>(load: () => Promise<T>, every?: number) {
  const [state, setState] = useState<State<T> | null>(null)
  const newest = useRef(0)

  const reload = useCallback(async () => {
    const request = ++newest.current
    let data: T | null = null
    let error: unknown = null
    try {
      data = await load()
    } catch (e) {
      error = e
    }
    if (request !== newest.current) return // a later request knows more
    setState(old => ({ load, data: error && old?.load === load ? old.data : data, error }))
  }, [load])

  useEffect(() => {
    let timer: ReturnType<typeof setTimeout>
    let stopped = false
    const loop = async () => {
      await reload()
      if (every && !stopped) timer = setTimeout(loop, every)
    }
    timer = setTimeout(loop, 0)
    return () => {
      stopped = true
      clearTimeout(timer)
    }
  }, [reload, every])

  const current = state?.load === load ? state : null
  return { data: current?.data ?? null, error: current?.error ?? null, reload }
}
