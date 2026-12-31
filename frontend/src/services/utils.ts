export async function copyToClipboard(text:string){
  try{
    await navigator.clipboard.writeText(text)
    return true
  }catch{
    try{
      const ta = document.createElement('textarea')
      ta.value = text
      document.body.appendChild(ta)
      ta.select()
      const copied = document.execCommand('copy')
      document.body.removeChild(ta)
      return copied
    }catch{
      return false
    }
  }
}

export function isValidEmail(email:string){
  return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)
}

/** A scraped title without control characters and characters that turn the reading direction. Empty if nothing visible is left */
export function cleanTitle(title?: string | null) {
  const clean = (title ?? '').replace(/\s+/g, ' ').replace(/[\p{Cc}\p{Bidi_Control}]/gu, '').trim()
  return /[\p{L}\p{N}\p{P}\p{S}]/u.test(clean) ? clean : ''
}

export function hostOf(url?: string) {
  try {
    return new URL(url ?? '').host
  } catch {
    return url ?? ''
  }
}
