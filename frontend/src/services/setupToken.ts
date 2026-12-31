let token = ''

/**
 * The one-time token behind # of a setup link. It is taken out of the address bar at once, so that it stays neither
 * there nor in the history, and it is kept only in memory: after a reload the link must be opened again.
 */
export function takeToken() {
  if (/^\/setup\/?$/.test(window.location.pathname) && window.location.hash) {
    token = /^#([\w-]+)/.exec(window.location.hash)?.[1] ?? ''
    window.history.replaceState(null, '', '/setup')
  }
  return token
}

export function forgetToken() {
  token = ''
}
