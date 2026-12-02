import { useEffect, useRef, useState } from 'react'
import './App.css'
import { MessageList } from './components/MessageList'
import { InputBox } from './components/InputBox'
import { fetchAdvice } from './api/advice'
import { fetchChampionNames } from './api/championList'
import { askClient } from './api/ask'
import { lcuClient, HOSTED_DEMO, type LcuChampSelectState } from './api/lcu'
import { parseSlashCommand } from './commands'
import { submitReport, type ReportCategory } from './api/report'
import type { ChatMessage } from './chatTypes'

let idCounter = 0
function nextId(): string {
  idCounter += 1
  return `msg-${idCounter}`
}

export default function App() {
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [busy, setBusy] = useState(false)
  const champSelectRef = useRef<LcuChampSelectState>(null)

  function pushMessage(message: ChatMessage) {
    setMessages((prev) => [...prev, message])
  }

  // Used by both LCU auto-detect and the /advice command.
  async function fetchAndRenderAdvice(champA: string, champB: string, role: string, rank: string) {
    try {
      const result = await fetchAdvice({ champA, champB, role, rank })
      pushMessage({ id: nextId(), kind: 'advice', champA, champB, result })
    } catch {
      pushMessage({ id: nextId(), kind: 'error', text: 'Could not reach the advice service. Is the backend running?' })
    }
  }

  async function runAdviceLookup(state: NonNullable<LcuChampSelectState>) {
    pushMessage({
      id: nextId(),
      kind: 'user',
      text: `Champ select detected: ${state.champA} vs ${state.champB} (${state.role}, ${state.rank})`,
    })
    await fetchAndRenderAdvice(state.champA, state.champB, state.role, state.rank)
  }

  useEffect(() => {
    // The hosted demo can't see the local League client, so say so once.
    if (HOSTED_DEMO) {
      pushMessage({
        id: nextId(),
        kind: 'error',
        text: 'Champ-select auto-detect is not available in this hosted demo -- it requires running the backend locally alongside League. Use /advice to enter a matchup manually.',
      })
      return
    }

    // The listener re-sends the same state every poll. Only look up advice when it changes.
    const unsubscribe = lcuClient.onChampSelect((state) => {
      const changed =
        state?.champA !== champSelectRef.current?.champA ||
        state?.champB !== champSelectRef.current?.champB ||
        state?.role !== champSelectRef.current?.role ||
        state?.rank !== champSelectRef.current?.rank
      champSelectRef.current = state
      if (state && changed) void runAdviceLookup(state)
    })
    return unsubscribe
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  async function runAsk(question: string) {
    const state = champSelectRef.current
    const assistantId = nextId()
    pushMessage({ id: assistantId, kind: 'assistant-text', text: '', streaming: true })
    setBusy(true)
    try {
      for await (const chunk of askClient.ask({
        question,
        champA: state?.champA ?? 'unknown',
        champB: state?.champB ?? 'unknown',
        role: state?.role ?? 'unknown',
        rank: state?.rank ?? 'unknown',
      })) {
        setMessages((prev) =>
          prev.map((m) => (m.id === assistantId && m.kind === 'assistant-text' ? { ...m, text: m.text + chunk } : m)),
        )
      }
    } catch (err) {
      pushMessage({
        id: nextId(),
        kind: 'error',
        text: err instanceof Error ? err.message : 'The /ask request failed unexpectedly.',
      })
    } finally {
      setMessages((prev) =>
        prev.map((m) => (m.id === assistantId && m.kind === 'assistant-text' ? { ...m, streaming: false } : m)),
      )
      setBusy(false)
    }
  }

  async function runReport(category: ReportCategory, message: string) {
    const state = champSelectRef.current
    try {
      await submitReport({
        category,
        message,
        champA: state?.champA,
        champB: state?.champB,
        role: state?.role,
        rank: state?.rank,
      })
      pushMessage({ id: nextId(), kind: 'assistant-text', text: 'Thanks, report submitted.', streaming: false })
    } catch (err) {
      pushMessage({
        id: nextId(),
        kind: 'error',
        text: err instanceof Error ? err.message : 'The /report request failed unexpectedly.',
      })
    }
  }

  async function handleSubmit(text: string) {
    pushMessage({ id: nextId(), kind: 'user', text })

    if (!text.startsWith('/')) {
      await runAsk(text)
      return
    }

    setBusy(true)
    try {
      // Only /advice needs the champion list.
      const commandWord = text.trim().slice(1).split(/\s+/)[0]?.toLowerCase()
      const championNames = commandWord === 'advice' ? await fetchChampionNames() : []
      const command = parseSlashCommand(text, championNames)
      switch (command.kind) {
        case 'help':
          pushMessage({ id: nextId(), kind: 'help' })
          return
        case 'advice_incomplete':
        case 'report_incomplete':
          pushMessage({ id: nextId(), kind: 'error', text: command.message })
          return
        case 'unrecognized':
          pushMessage({
            id: nextId(),
            kind: 'error',
            text: `"${command.raw}" isn't a recognized command. Try /help.`,
          })
          return
        case 'advice':
          await fetchAndRenderAdvice(command.champA, command.champB, command.role, command.rank)
          return
        case 'report':
          await runReport(command.category, command.message)
          return
        case 'ask':
          await runAsk(command.question)
          return
      }
    } catch {
      pushMessage({
        id: nextId(),
        kind: 'error',
        text: 'Could not load the champion list, so /advice can\'t validate names right now. Is the network reachable?',
      })
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="app-shell">
      <header className="app-header">
        <div className="app-header__inner">
          <h1>lol-matchbook</h1>
          <p>League matchup advice</p>
        </div>
      </header>
      <main className="app-main">
        <MessageList messages={messages} />
        <InputBox onSubmit={(text) => void handleSubmit(text)} disabled={busy} />
      </main>
    </div>
  )
}
