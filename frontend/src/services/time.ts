const DATE: Intl.DateTimeFormatOptions = { day: 'numeric', month: 'short', year: 'numeric' }
const TIME: Intl.DateTimeFormatOptions = { hour: '2-digit', minute: '2-digit', hour12: false }

/**
 * One form for every time that somebody may compare: "3 Jan 2027, 11:02 (10:02 UTC)". The local one is easy to read, the other
 * means the same everywhere. `zone` is for tests.
 */
export function timeText(value: string | number, zone?: string) {
  const at = new Date(typeof value === 'number' ? value * 1000 : value)
  if (Number.isNaN(at.getTime())) return 'Time not known'
  const part = (options: Intl.DateTimeFormatOptions, timeZone?: string) => new Intl.DateTimeFormat('en-GB', { ...options, timeZone }).format(at)
  const [day, clock, utcDay, utcClock] = [part(DATE, zone), part(TIME, zone), part(DATE, 'UTC'), part(TIME, 'UTC')]
  if (day === utcDay && clock === utcClock) return `${day}, ${clock} UTC`
  return `${day}, ${clock} (${day === utcDay ? '' : `${utcDay}, `}${utcClock} UTC)`
}
