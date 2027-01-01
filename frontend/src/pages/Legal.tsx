import policy from '../../legal/policy.md?raw'
import privacy from '../../legal/privacy.md?raw'
import LoadFailed from '../components/LoadFailed'
import Markdown from '../components/Markdown'
import { useLoad } from '../hooks/useLoad'
import { getAbout } from '../services/about'

const MISSING = 'not provided by the operator'

export default function Legal({ page }: { page: 'policy' | 'privacy' }) {
  const { data: about, error, reload } = useLoad(getAbout)
  /** An empty text must never look as if it were complete */
  const show = (text?: string) => (about ? text?.trim() || MISSING : error === null ? '…' : 'could not be loaded')
  const values = {
    operator: about?.operator_name.trim() || `(name: ${show()})`,
    contact: show(about?.operator_contact),
  }
  const rows = [
    ['Run by', show(about?.operator_name)],
    ['Contact', values.contact],
    ['Contact for abuse reports', show(about?.abuse_contact)],
    ['Purpose', show(about?.purpose)],
  ]
  if (page === 'privacy') {
    const kept = (days?: number | null) => (about ? (days ? `deleted after ${days} days` : 'no automatic deletion') : show())
    rows.push(['Request log', kept(about?.keep_logs_days)], ['Saved pages', about?.keep_pages_days ? `${kept(about.keep_pages_days)}, except pages in a case and hidden pages` : kept(about?.keep_pages_days)])
  }
  return (
    <div className="mx-auto max-w-3xl">
      <section aria-label="About this installation" className="mb-8 space-y-3 rounded-md border p-4 text-sm">
        <p className="font-medium">About this installation</p>
        {error !== null && <LoadFailed what="who runs it" error={error} onRetry={reload} />}
        <dl className="space-y-2">
          {rows.map(([name, value]) => (
            <div key={name}>
              <dt className="text-xs text-muted-foreground">{name}</dt>
              <dd className="whitespace-pre-wrap">{value}</dd>
            </div>
          ))}
        </dl>
      </section>
      <Markdown text={page === 'policy' ? policy : privacy} values={values} />
    </div>
  )
}
