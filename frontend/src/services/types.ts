/** Answers of the backend that more than one page uses */

export type UserInfo = { id: number; username: string; role: string | null }

/** Written by Analyser.summary(). Pages saved by older versions can miss fields */
export type ContentSummary = Partial<{
  title: string | null
  final_url: string
  redirect_count: number
  total_urls: number
  total_images: number
  total_crypto_addresses: number
  total_regular_emails: number
}>

/** One row of /scrap/my-scraps. `earlier` only with ?latest=1 */
export type ScrapSession = {
  id: number
  created_at: string
  earlier?: number
  content_summary: ContentSummary
}
