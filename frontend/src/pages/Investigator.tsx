import { useCallback, useEffect, useRef, useState } from 'react'
import type { FormEvent, KeyboardEvent } from 'react'
import { Plus, Send, Square, Trash2 } from 'lucide-react'
import { useNewQuery } from '../hooks/useNewQuery'
import { isActive } from '../services/agents'
import { refreshAlerts } from '../services/alerts'
import api, { ApiError } from '../services/api'
import { refusal, type LimitName } from '../services/limits'
import { mayLeave } from '../services/unsaved'
import { Button } from '../components/ui/button'
import Cases from '../components/Cases'
import AppLink from '../components/AppLink'
import ChatTurn, { type Turn } from '../components/ChatTurn'
import LimitUsage from '../components/LimitUsage'
import Proposals from '../components/Proposals'
import Watches from '../components/Watches'
import ErrorPage from './ErrorPage'

type Chat = { id: number; title: string; updated_at: number }
type Agent = { name: string; does: string; example: string }
const QUESTIONS: LimitName[] = ['questions_per_day']
type Tab = 'chats' | 'cases' | 'watches' | 'proposals'

const TABS: [Tab, string][] = [['chats', 'Chat'], ['cases', 'Cases'], ['watches', 'Watches'], ['proposals', 'Proposals']]
const EXAMPLES = ['What have I saved so far?', 'Which wallets appear on more than one site?', 'Which of my sites are related?']

export default function Investigator() {
  const [chats, setChats] = useState<Chat[] | null>(null)
  const [open, setOpen] = useState<number | null>(null)
  const [turns, setTurns] = useState<Turn[]>([])
  const [text, setText] = useState(() => new URLSearchParams(window.location.search).get('ask') ?? '')
  const [agents, setAgents] = useState<Agent[]>([])
  const [enabled, setEnabled] = useState(true) // the server says so if not
  const [unseen, setUnseen] = useState(0)
  const [tab, setTab] = useState<Tab>(() => (new URLSearchParams(window.location.search).get('tab') === 'watches' ? 'watches' : 'chats'))
  const box = useRef<HTMLTextAreaElement>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [failure, setFailure] = useState<unknown>(null)
  const end = useRef<HTMLDivElement>(null)
  const active = isActive(turns[turns.length - 1])

  const loadChats = useCallback(async () => {
    try {
      const data = (await api.get('/api/chats')).data
      setChats(data.chats)
      setAgents(data.agents)
      setUnseen(data.unseen)
      setEnabled(data.enabled)
      setFailure(null)
    } catch (e) {
      setFailure(e)
    }
  }, [])

  const watchesSeen = useCallback(() => {
    loadChats()
    refreshAlerts()
  }, [loadChats])

  useEffect(() => {
    const timer = setTimeout(loadChats, 0)
    return () => clearTimeout(timer)
  }, [loadChats])

  // Follows the open chat: every second while an answer is being written
  useEffect(() => {
    if (open === null) return
    let stopped = false
    let timer: ReturnType<typeof setTimeout>
    const follow = async () => {
      let again = true
      let delay = 1000
      try {
        const chat = (await api.get(`/api/chats/${open}`)).data
        if (stopped) return
        setTurns(chat.turns)
        setError(null)
        again = isActive(chat.turns[chat.turns.length - 1])
      } catch (e) {
        if (stopped) return
        setError((e as Error).message)
        const status = e instanceof ApiError ? e.status : 0
        again = status < 400 || status >= 500 || status === 429 // the others, such as a lost login or a deleted chat, stay as they are
        delay = 5000
      }
      if (again) timer = setTimeout(follow, delay)
    }
    timer = setTimeout(follow, 0)
    return () => {
      stopped = true
      clearTimeout(timer)
    }
  }, [open, active])

  const last = turns[turns.length - 1]
  useEffect(() => {
    end.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [turns.length, last?.status])

  const reload = async () => {
    if (open !== null) await run(async () => setTurns((await api.get(`/api/chats/${open}`)).data.turns))
  }
  /** Another tab closes the open case, so an unsaved summary would be lost */
  const goTo = (next: Tab) => {
    if (next !== tab && !mayLeave()) return false
    setTab(next)
    return true
  }
  useNewQuery('tab', wanted => { if (wanted === 'watches') goTo(wanted) })
  const openChat = (id: number | null) => {
    setOpen(id)
    setTurns([])
    setError(null)
  }
  const show = (id: number | null) => {
    if (goTo('chats')) openChat(id)
  }

  const ask = async (question: string) => {
    if (!question.trim() || busy || active) return
    setBusy(true)
    try {
      const { id } = (await api.post(open === null ? '/api/chats' : `/api/chats/${open}/questions`, { question })).data
      setText('')
      setError(null)
      setTurns((await api.get(`/api/chats/${id}`)).data.turns)
      setOpen(id)
      loadChats()
    } catch (e) {
      setError(refusal(e))
      loadChats() // the chat may have been switched off or on meanwhile
    }
    setBusy(false)
  }

  const run = async (change: () => Promise<unknown>) => {
    try {
      await change()
      return true
    } catch (e) {
      setError((e as Error).message)
      return false
    }
  }
  const remove = async (chat: Chat) => {
    if (!window.confirm(`Delete the chat "${chat.title}"?`)) return
    if (await run(() => api.del(`/api/chats/${chat.id}`))) {
      if (open === chat.id) openChat(null)
      loadChats()
    }
  }

  const submit = (e: FormEvent) => {
    e.preventDefault()
    ask(text)
  }
  // While only "@" and a part of a name is typed, offer the agents that fit
  const tag = /^@([a-z_]*)$/i.exec(text)
  const offered = tag ? agents.filter(a => a.name.startsWith(tag[1].toLowerCase())) : []
  const pick = (agent: Agent) => {
    setText(`@${agent.name} `)
    box.current?.focus()
  }
  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (offered.length > 0 && (e.key === 'Tab' || e.key === 'Enter')) {
      e.preventDefault()
      pick(offered[0])
    } else if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault()
      ask(text)
    }
  }

  if (!chats) return failure ? <ErrorPage error={failure} /> : <p className="text-sm text-muted-foreground">Loading…</p>
  return (
    <div className="flex flex-col md:flex-row gap-6 md:h-[calc(100vh-8rem)]">
      <aside className="md:w-56 shrink-0 space-y-2 md:overflow-y-auto max-h-72 md:max-h-none overflow-y-auto">
        <nav className="grid grid-cols-2 gap-1 md:grid-cols-1">
          {TABS.filter(([key]) => key !== 'proposals' || agents.length > 1).map(([key, label]) => (
            <button key={key} aria-current={tab === key} onClick={() => goTo(key)}
              className={`rounded-md px-3 py-1.5 text-left text-sm ${tab === key ? 'bg-neutral-200 font-medium dark:bg-neutral-800' : ''}`}>
              {label}{key === 'watches' && unseen > 0 && ` (${unseen} new)`}
            </button>
          ))}
        </nav>
        <Button className="w-full" variant="secondary" onClick={() => show(null)}><Plus /> New chat</Button>
        <ul className="space-y-1">
          {chats.map(chat => (
            <li key={chat.id} className={`flex items-center rounded-md text-sm ${open === chat.id ? 'bg-neutral-200 dark:bg-neutral-800' : ''}`}>
              <button className="min-w-0 flex-1 truncate px-3 py-2 text-left" title={chat.title} onClick={() => (open !== chat.id ? show(chat.id) : goTo('chats'))}>
                {chat.title}
              </button>
              <button className="p-2 text-muted-foreground hover:text-danger" aria-label={`Delete ${chat.title}`} onClick={() => remove(chat)}>
                <Trash2 className="h-4 w-4" />
              </button>
            </li>
          ))}
        </ul>
      </aside>

      {tab !== 'chats' && (
        <section className="min-w-0 flex-1 md:overflow-y-auto">
          {tab === 'cases' && <Cases />}
          {tab === 'watches' && <Watches onSeen={watchesSeen} />}
          {tab === 'proposals' && <Proposals />}
        </section>
      )}
      <section className={`min-h-[60vh] min-w-0 flex-1 flex-col ${tab === 'chats' ? 'flex' : 'hidden'}`}>
        <div className="flex-1 space-y-6 overflow-y-auto pb-4" aria-live="polite">
          {open === null && (
            <div className="space-y-4 py-8 text-center">
              <h1 className="text-2xl font-semibold">Ask about your saved pages</h1>
              <p className="text-sm text-muted-foreground">
                The investigator reads only pages you scraped. It runs on the server of this installation. Other users and
                administrators cannot see your chats in the app. Whoever runs the server can read its database.
                {agents.length > 1 && ' Type @ to ask another agent.'}
              </p>
              <div className="flex flex-wrap justify-center gap-2">
                {EXAMPLES.map(q => <Button key={q} size="sm" variant="secondary" disabled={busy} onClick={() => ask(q)}>{q}</Button>)}
              </div>
            </div>
          )}
          {turns.map(turn => <ChatTurn key={turn.id} turn={turn} onChange={reload} />)}
          <div ref={end} />
        </div>

        {!enabled && (
          <p className="pb-2 text-sm">
            The chat is switched off. An administrator can start it on the Agents page.
            {agents.length > 1 && <> <AppLink className="underline" href="/agents">Open the agents</AppLink></>}
          </p>
        )}
        {error && <p role="alert" className="pb-2 text-sm text-danger">{error}</p>}
        {offered.length > 0 && (
          <ul className="mb-2 rounded-md border text-sm">
            {offered.map(a => (
              <li key={a.name}>
                <button className="w-full px-3 py-2 text-left hover:bg-neutral-100 dark:hover:bg-neutral-800" onClick={() => pick(a)}>
                  <b>@{a.name}</b> {a.does}. <span className="text-muted-foreground">Example: @{a.name} {a.example}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
        <form onSubmit={submit} className="flex items-end gap-2">
          <textarea
            ref={box}
            className="flex-1 resize-none rounded-md border border-input bg-background px-3 py-2 text-sm"
            rows={2} maxLength={1000} aria-label="Your question" placeholder="Ask a question. Enter sends it."
            value={text} onChange={e => setText(e.target.value)} onKeyDown={onKey}
          />
          {active
            ? <Button type="button" variant="destructive" onClick={() => run(() => api.post(`/api/chats/${open}/stop`))}><Square /> Stop</Button>
            : <Button type="submit" disabled={busy || text.trim().length < 2}><Send /> Send</Button>}
        </form>
        <div className="flex flex-wrap gap-x-4 pt-1 text-xs text-muted-foreground">
          <p>Answers can be wrong. Check the quoted pages.</p>
          <LimitUsage names={QUESTIONS} version={busy} />
        </div>
      </section>
    </div>
  )
}
