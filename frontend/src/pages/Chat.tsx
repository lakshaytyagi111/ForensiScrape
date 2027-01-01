import { useCallback, useEffect, useRef, useState } from 'react'
import type { FormEvent, KeyboardEvent } from 'react'
import { Plus, Send, Square, Trash2 } from 'lucide-react'
import { useNewQuery } from '../hooks/useNewQuery'
import { isActive } from '../services/agents'
import { refreshAlerts } from '../services/alerts'
import api, { ApiError } from '../services/api'
import { refusal, type LimitName } from '../services/limits'
import { inOrder, pollDelay, type ChatRequest, type Offer } from '../services/chatRequests'
import { mayLeave } from '../services/unsaved'
import { Button } from '../components/ui/button'
import Cases from '../components/Cases'
import AppLink from '../components/AppLink'
import ChatRequestCard from '../components/ChatRequestCard'
import ChatTurn, { type Turn } from '../components/ChatTurn'
import LimitUsage from '../components/LimitUsage'
import Proposals from '../components/Proposals'
import RequestForm from '../components/RequestForm'
import Watches from '../components/Watches'
import ErrorPage from './ErrorPage'

type Chat = { id: number; title: string; updated_at: number }
type Agent = { name: string; does: string; example: string }
const NO_OFFER: Offer = { scrape: false, crawl: false, needs_approval: true, max_pages: 0, max_depth: 0 }
const REQUESTS: (Agent & { name: 'scrape' | 'crawl' })[] = [
  { name: 'scrape', does: 'Save one page', example: 'example.onion' },
  { name: 'crawl', does: 'Visit the pages of a site', example: 'example.onion up to 20 pages' },
]
const QUESTIONS: LimitName[] = ['questions_per_day']
type Tab = 'chats' | 'cases' | 'watches' | 'proposals'

const TABS: [Tab, string][] = [['chats', 'Chat'], ['cases', 'Cases'], ['watches', 'Watches'], ['proposals', 'Proposals']]
const EXAMPLES = ['What have I saved so far?', 'Which wallets appear on more than one site?', 'Which of my sites are related?']

const chatIn = (value: string | null) => (value && /^\d{1,15}$/.test(value) ? Number(value) : null)

export default function Investigator() {
  const [chats, setChats] = useState<Chat[] | null>(null)
  const [open, setOpen] = useState<number | null>(() => chatIn(new URLSearchParams(window.location.search).get('chat')))
  const [turns, setTurns] = useState<Turn[]>([])
  const [requests, setRequests] = useState<ChatRequest[]>([])
  const [offer, setOffer] = useState(NO_OFFER)
  const [formOpen, setFormOpen] = useState(false)
  const [newest, setNewest] = useState<number | null>(null) // the request made here last: its card takes the focus
  const [changes, setChanges] = useState(0) // of requests on this page: an answer that was on its way is old now
  const formButton = useRef<HTMLButtonElement>(null)
  const [text, setText] = useState(() => new URLSearchParams(window.location.search).get('ask') ?? '')
  const [agents, setAgents] = useState<Agent[]>([])
  const [enabled, setEnabled] = useState(true) // the server says so if not
  const [unseen, setUnseen] = useState(0)
  const [tab, setTab] = useState<Tab>(() => (new URLSearchParams(window.location.search).get('tab') === 'watches' ? 'watches' : 'chats'))
  const box = useRef<HTMLTextAreaElement>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [lost, setLost] = useState<string | null>(null) // why the open chat cannot be followed now
  const [missing, setMissing] = useState(false) // the chat that was open is gone, or never existed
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
      setOffer(data.requests)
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

  // Follows the open chat: every second while an answer is being written or a page is scraped, slowly while a request waits
  useEffect(() => {
    if (open === null) return
    let stopped = false
    let timer: ReturnType<typeof setTimeout>
    const follow = async () => {
      let delay: number | null = 5000
      try {
        const chat = (await api.get(`/api/chats/${open}`)).data
        if (stopped) return
        setTurns(chat.turns)
        setRequests(chat.requests)
        setLost(null)
        delay = pollDelay(chat.turns, chat.requests)
      } catch (e) {
        if (stopped) return
        const status = e instanceof ApiError ? e.status : 0
        if (status === 404) {
          setOpen(null)
          setTurns([])
          setRequests([])
          return setMissing(true)
        }
        setLost((e as Error).message)
        if (status >= 400 && status < 500 && status !== 429) delay = null // such as a lost login or a deleted chat: that stays as it is
      }
      if (delay !== null) timer = setTimeout(follow, delay)
    }
    timer = setTimeout(follow, 0)
    return () => {
      stopped = true
      clearTimeout(timer)
    }
  }, [open, active, changes])

  // Reloading the page, or coming back to it, opens the same chat
  const address = useRef(open)
  useEffect(() => {
    if (address.current === open) return
    address.current = open
    window.history.replaceState(window.history.state, '', open === null ? '/investigator' : `/investigator?chat=${open}`)
  }, [open])

  const last = turns[turns.length - 1]
  useEffect(() => {
    end.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [turns.length, requests.length, last?.status])

  const reload = async () => {
    if (open !== null) await run(() => fill(open))
  }
  const fill = async (id: number) => {
    const chat = (await api.get(`/api/chats/${id}`)).data
    setTurns(chat.turns)
    setRequests(chat.requests)
  }
  /** Shows the chat with a request that was just made */
  const showRequest = async (chat: number, request: number) => {
    setNewest(request)
    setFormOpen(false)
    setError(null)
    await fill(chat)
    setOpen(chat)
    setChanges(n => n + 1)
    loadChats()
  }
  const changeRequest = (now: ChatRequest) => {
    setRequests(old => old.map(request => (request.id === now.id ? now : request)))
    setChanges(n => n + 1)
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
    setRequests([])
    setFormOpen(false)
    setNewest(null)
    setError(null)
    setLost(null)
    setMissing(false)
  }
  const show = (id: number | null) => {
    if (!goTo('chats')) return
    if (id === null || id !== open) openChat(id)
    else setChanges(n => n + 1) // a link to the chat that is open already: ask again for what is new
  }
  useNewQuery('chat', wanted => show(chatIn(wanted)))

  const ask = async (question: string) => {
    if (!question.trim() || busy || active) return
    setBusy(true)
    try {
      const { id, request_id } = (await api.post(open === null ? '/api/chats' : `/api/chats/${open}/questions`, { question })).data
      setText('')
      setError(null)
      if (request_id) await showRequest(id, request_id)
      else {
        await fill(id)
        setOpen(id)
        loadChats()
      }
    } catch (e) {
      setError(refusal(e))
      loadChats() // the chat may have been switched off or on meanwhile
    }
    setBusy(false)
  }

  const run = async (change: () => Promise<unknown>) => {
    setError(null)
    try {
      await change()
      return true
    } catch (e) {
      setError((e as Error).message)
      return false
    }
  }
  const remove = async (chat: Chat) => {
    if (!window.confirm(`Delete the chat "${chat.title}"? Open requests in it are withdrawn. A scrape or crawl that already runs goes on, and saved pages stay.`)) return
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
  const offered = tag ? [...agents, ...REQUESTS.filter(r => offer[r.name])].filter(a => a.name.startsWith(tag[1].toLowerCase())) : []
  const canRequest = offer.scrape || offer.crawl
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
              {missing && <p role="alert">That chat does not exist any more. You can start a new one here.</p>}
              <h1 className="text-2xl font-semibold">Ask about your saved pages</h1>
              <p className="text-sm text-muted-foreground">
                The investigator reads only pages you saved, and crawled pages of sites that were approved for you. It runs on the server of this installation. Other users and
                administrators cannot see your chats in the app. Whoever runs the server can read its database.
                {agents.length > 1 && ' Type @ to ask another agent.'}
              </p>
              {enabled && <div className="flex flex-wrap justify-center gap-2">
                {EXAMPLES.map(q => <Button key={q} size="sm" variant="secondary" disabled={busy} onClick={() => ask(q)}>{q}</Button>)}
              </div>}
            </div>
          )}
          {inOrder(turns, requests).map(({ turn, request }) => turn ? (
            <ChatTurn key={`t${turn.id}`} turn={turn} onChange={reload} onScrape={!offer.scrape ? undefined : async url => {
              const { id, request_id } = (await api.post('/api/chats/requests', { kind: 'scrape', url, run_id: turn.id })).data
              await showRequest(id, request_id)
            }} />
          ) : (
            <ChatRequestCard key={`r${request.id}`} request={request} isNew={request.id === newest} onChange={changeRequest} onReload={reload}
              onNew={id => { if (open !== null) run(() => showRequest(open, id)) }} onCancelled={() => box.current?.focus()} />
          ))}
          <div ref={end} />
        </div>

        {!enabled && (
          <p className="pb-2 text-sm">
            The chat is switched off. An administrator can start it on the Agents page.
            {canRequest && ' You can still scrape and crawl from here.'}
            {agents.length > 1 && <> <AppLink className="underline" href="/agents">Open the agents</AppLink></>}
          </p>
        )}
        {(error ?? lost) && <p role="alert" className="pb-2 text-sm text-danger">{error ?? lost}</p>}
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
        {formOpen && (
          <RequestForm offer={offer} chatId={open} onCreated={(chat, request) => run(() => showRequest(chat, request))}
            onCancel={() => { setFormOpen(false); formButton.current?.focus() }} />
        )}
        <form onSubmit={submit} className="flex items-end gap-2">
          <textarea
            ref={box}
            className="flex-1 resize-none rounded-md border border-input bg-background px-3 py-2 text-sm"
            rows={2} maxLength={/^\s*@(scrape|crawl)\s/i.test(text) ? 2200 : 1000 /* an address can be long */} aria-label="Your question" placeholder="Ask a question. Enter sends it."
            value={text} onChange={e => setText(e.target.value)} onKeyDown={onKey}
          />
          {active
            ? <Button type="button" variant="destructive" onClick={() => run(() => api.post(`/api/chats/${open}/stop`))}><Square /> Stop</Button>
            : <Button type="submit" disabled={busy || text.trim().length < 2}><Send /> Send</Button>}
        </form>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 pt-2 text-xs text-muted-foreground">
          {canRequest && (
            <Button ref={formButton} type="button" size="sm" variant="outline" className="text-foreground" aria-expanded={formOpen} onClick={() => setFormOpen(!formOpen)}>
              {offer.scrape && offer.crawl ? 'Scrape or crawl' : offer.scrape ? 'Scrape a page' : 'Crawl a site'}
            </Button>
          )}
          <p>Answers can be wrong. Check the quoted pages.</p>
          <LimitUsage names={QUESTIONS} version={busy} />
        </div>
      </section>
    </div>
  )
}
