/**
 * Client for GET /advice. The backend returns one of five shapes:
 *   hit                 200 { early, mid, late }
 *   wider_rank_fallback 200 { early, mid, late, source: "wider_rank_fallback" }
 *   abstention          200 { status: "abstention", reason }
 *   archetype_fallback  200 { status: "archetype_fallback", champ_a_blurb, champ_b_blurb }
 *   not_precomputed     404 { status: "not_precomputed" }
 */

export type AdviceRequest = {
  champA: string
  champB: string
  role: string
  rank: string
}

export type AdvicePhaseText = {
  early: string
  mid: string
  late: string
}

export type AdviceResult =
  | { kind: 'hit'; phases: AdvicePhaseText }
  | { kind: 'wider_rank_fallback'; phases: AdvicePhaseText }
  | { kind: 'abstention'; reason: string }
  | { kind: 'archetype_fallback'; champABlurb: string; champBBlurb: string }
  | { kind: 'not_precomputed' }

// Set VITE_API_URL for a hosted backend. Defaults to the local dev server.
export const DEFAULT_ADVICE_BASE_URL = import.meta.env.VITE_API_URL ?? 'http://127.0.0.1:8000'

export function classifyAdviceResponse(status: number, body: Record<string, unknown>): AdviceResult {
  if (status === 404 || body.status === 'not_precomputed') {
    return { kind: 'not_precomputed' }
  }
  if (body.status === 'abstention') {
    return { kind: 'abstention', reason: String(body.reason ?? '') }
  }
  if (body.status === 'archetype_fallback') {
    return {
      kind: 'archetype_fallback',
      champABlurb: String(body.champ_a_blurb ?? ''),
      champBBlurb: String(body.champ_b_blurb ?? ''),
    }
  }
  const phases: AdvicePhaseText = {
    early: String(body.early ?? ''),
    mid: String(body.mid ?? ''),
    late: String(body.late ?? ''),
  }
  if (body.source === 'wider_rank_fallback') {
    return { kind: 'wider_rank_fallback', phases }
  }
  return { kind: 'hit', phases }
}

export async function fetchAdvice(
  req: AdviceRequest,
  baseUrl: string = DEFAULT_ADVICE_BASE_URL,
): Promise<AdviceResult> {
  const params = new URLSearchParams({
    champ_a: req.champA,
    champ_b: req.champB,
    role: req.role,
    rank: req.rank,
  })
  const res = await fetch(`${baseUrl}/advice?${params.toString()}`)
  const body = await res.json()
  return classifyAdviceResponse(res.status, body)
}
