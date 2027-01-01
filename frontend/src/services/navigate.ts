/** Opens another page of this app, without loading the app again. App may ask first if something is unsaved */
export function go(path: string) {
  window.history.pushState({}, '', path)
  window.dispatchEvent(new PopStateEvent('popstate'))
}

/** Instead of the present page, so that Back does not return to it */
export function goInstead(path: string, state: object = {}) {
  window.history.replaceState(state, '', path)
  window.dispatchEvent(new PopStateEvent('popstate'))
}
