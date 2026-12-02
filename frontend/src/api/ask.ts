/**
 * Client for the /ask WebSocket. Sends {question, champ_a, champ_b, role, rank}.
 * Server messages: chunk (text), warning (fact check flagged something),
 * done, or error.
 */
export type AskRequest = {
  question: string
  champA: string
  champB: string
  role: string
  rank: string
}

export interface AskClient {
  /** Yields response text incrementally, matching the real streamed shape. */
  ask(req: AskRequest): AsyncGenerator<string, void, unknown>
}

// Same backend as /advice; http(s) becomes ws(s).
import { DEFAULT_ADVICE_BASE_URL } from './advice'

export const DEFAULT_ASK_WS_URL = `${DEFAULT_ADVICE_BASE_URL.replace(/^http/, 'ws')}/ask`

type AskServerMessage =
  | { type: 'chunk'; text: string }
  | { type: 'warning'; message: string }
  | { type: 'done' }
  | { type: 'error'; message: string }

// The hosted demo backend is too small to run the model.
const HOSTED_DEMO = Boolean(import.meta.env.VITE_HOSTED_DEMO)

export const askClient: AskClient = {
  async *ask(req: AskRequest) {
    if (HOSTED_DEMO) {
      throw new Error('/ask is not available in this hosted demo -- try /advice for a precomputed matchup instead.')
    }

    const ws = new WebSocket(DEFAULT_ASK_WS_URL)

    // Queue WebSocket messages so the generator can await them.
    const queue: AskServerMessage[] = []
    let resolveNext: (() => void) | null = null
    let closedUnexpectedly = false

    function wake() {
      resolveNext?.()
      resolveNext = null
    }

    ws.addEventListener('message', (event) => {
      queue.push(JSON.parse(event.data as string) as AskServerMessage)
      wake()
    })
    ws.addEventListener('close', (event) => {
      if (!event.wasClean) closedUnexpectedly = true
      wake()
    })
    ws.addEventListener('error', () => {
      closedUnexpectedly = true
      wake()
    })

    await new Promise<void>((resolve, reject) => {
      ws.addEventListener('open', () => resolve(), { once: true })
      ws.addEventListener('error', () => reject(new Error('Could not connect to the /ask service.')), { once: true })
    })

    ws.send(
      JSON.stringify({
        question: req.question,
        champ_a: req.champA,
        champ_b: req.champB,
        role: req.role,
        rank: req.rank,
      }),
    )

    try {
      while (true) {
        if (queue.length === 0) {
          if (closedUnexpectedly) {
            throw new Error('Lost connection to the /ask service before it finished responding.')
          }
          await new Promise<void>((resolve) => {
            resolveNext = resolve
          })
          continue
        }
        const msg = queue.shift() as AskServerMessage
        if (msg.type === 'chunk') {
          yield msg.text
        } else if (msg.type === 'warning') {
          yield `\n\n⚠️ ${msg.message}`
        } else if (msg.type === 'done') {
          return
        } else {
          throw new Error(msg.message)
        }
      }
    } finally {
      ws.close()
    }
  },
}
