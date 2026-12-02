/**
 * Listens to the backend's /lcu WebSocket for champ-select state.
 * {"type": "idle"} and picks without an opponent yet both map to null.
 */
import { DEFAULT_ADVICE_BASE_URL } from './advice'

// The hosted demo backend can't see the visitor's League client, so auto-detect is off there.
export const HOSTED_DEMO = Boolean(import.meta.env.VITE_HOSTED_DEMO)

export type LcuChampSelectState = {
  champA: string
  champB: string
  role: string
  rank: string
} | null

export interface LcuClient {
  /** Subscribes to champ-select pushes; returns an unsubscribe function. */
  onChampSelect(callback: (state: LcuChampSelectState) => void): () => void
}

export const DEFAULT_LCU_WS_URL = `${DEFAULT_ADVICE_BASE_URL.replace(/^http/, 'ws')}/lcu`

type LcuServerMessage =
  | { type: 'idle' }
  | { type: 'champ_select'; champ_a: string; champ_b: string | null; role: string; rank: string }

export const lcuClient: LcuClient = {
  onChampSelect(callback) {
    if (HOSTED_DEMO) {
      return () => {}
    }

    const ws = new WebSocket(DEFAULT_LCU_WS_URL)

    ws.addEventListener('message', (event) => {
      const msg = JSON.parse(event.data as string) as LcuServerMessage
      if (msg.type === 'champ_select' && msg.champ_a && msg.champ_b) {
        callback({ champA: msg.champ_a, champB: msg.champ_b, role: msg.role, rank: msg.rank })
      } else {
        callback(null)
      }
    })
    // A closed connection just means no more updates, not an error.
    ws.addEventListener('close', () => callback(null))
    ws.addEventListener('error', () => callback(null))

    return () => ws.close()
  },
}
