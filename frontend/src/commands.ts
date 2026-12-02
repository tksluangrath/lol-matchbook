/** Parses slash commands from the chat input. Plain text goes to /ask (App.tsx decides that). */

// Role values match the backend. "utility" is accepted as an alias for "support".
export const REAL_ROLES = ['top', 'jungle', 'middle', 'bottom', 'support'] as const
// Only emerald has precomputed data. Other ranks fall back to it on the backend.
export const REAL_RANKS = [
  'iron', 'bronze', 'silver', 'gold', 'platinum', 'emerald', 'diamond',
  'master', 'grandmaster', 'challenger',
] as const

export type Role = (typeof REAL_ROLES)[number]
export type Rank = (typeof REAL_RANKS)[number]

const ROLE_ALIASES: Record<string, Role> = { utility: 'support' }

// Must match Report.category in backend/app/models.py.
export const REPORT_CATEGORIES = ['bug', 'matchup'] as const
type ReportSubcommand = (typeof REPORT_CATEGORIES)[number]
export type ReportCategory = 'bug' | 'matchup_mistake'
const REPORT_CATEGORY_MAP: Record<ReportSubcommand, ReportCategory> = {
  bug: 'bug',
  matchup: 'matchup_mistake',
}

export type ParsedCommand =
  | { kind: 'help' }
  | { kind: 'ask'; question: string }
  | { kind: 'advice'; champA: string; champB: string; rank: Rank; role: Role }
  | { kind: 'advice_incomplete'; message: string }
  | { kind: 'report'; category: ReportCategory; message: string }
  | { kind: 'report_incomplete'; message: string }
  | { kind: 'unrecognized'; raw: string }

/** Rendered as a list by MessageList. */
export const HELP_COMMANDS: { command: string; description: string }[] = [
  { command: '/help', description: 'Show this list' },
  {
    command: '/advice <champA> vs <champB> [rank] [role]',
    description: 'Matchup advice for early, mid, and late game',
  },
  { command: '/ask <question>', description: 'Ask a follow-up question (or just type it)' },
  {
    command: '/report <bug|matchup> <message>',
    description: 'Flag a bug or a wrong-looking matchup call',
  },
]

/** Strips punctuation/spaces and lowercases, so "Kai'Sa" / "kaisa" / "Kai Sa" all match. */
function normalizeChampName(s: string): string {
  return s.toLowerCase().replace(/[^a-z0-9]/g, '')
}

/**
 * Data Dragon keys that are a different word from what players type.
 */
const CHAMPION_NAME_ALIASES: Record<string, string> = {
  wukong: 'monkeyking',
}

/** Finds `raw` in the champion list, ignoring case and punctuation. Returns the proper name. */
export function matchChampion(raw: string, realChampionNames: string[]): string | null {
  const normalized = normalizeChampName(raw)
  if (!normalized) return null
  const target = CHAMPION_NAME_ALIASES[normalized] ?? normalized
  const hit = realChampionNames.find((name) => normalizeChampName(name) === target)
  return hit ?? null
}

function matchToken<T extends string>(token: string, values: readonly T[]): T | undefined {
  const lower = token.toLowerCase()
  return values.find((v) => v === lower)
}

function parseAdvice(argsText: string, realChampionNames: string[]): ParsedCommand {
  const parts = argsText.split(/\s+vs\s+/i)
  if (parts.length !== 2 || !parts[0].trim() || !parts[1].trim()) {
    return {
      kind: 'advice_incomplete',
      message: 'Usage: /advice <champA> vs <champB> [rank] [role]',
    }
  }

  const champARaw = parts[0].trim()

  // champB can be several words ("Miss Fortune"), so pull out rank/role tokens first.
  const tokens = parts[1].trim().split(/\s+/)
  let rank: Rank | undefined
  let role: Role | undefined
  const champBTokens: string[] = []
  for (const token of tokens) {
    if (!rank) {
      const r = matchToken(token, REAL_RANKS)
      if (r) {
        rank = r
        continue
      }
    }
    if (!role) {
      const r = matchToken(token, REAL_ROLES) ?? ROLE_ALIASES[token.toLowerCase()]
      if (r) {
        role = r
        continue
      }
    }
    champBTokens.push(token)
  }
  const champBRaw = champBTokens.join(' ')
  if (!champBRaw) {
    return {
      kind: 'advice_incomplete',
      message: 'Missing champB name -- try: /advice <champA> vs <champB> [rank] [role]',
    }
  }

  const champA = matchChampion(champARaw, realChampionNames)
  const champB = matchChampion(champBRaw, realChampionNames)

  const unknownNames = [!champA ? champARaw : null, !champB ? champBRaw : null].filter(
    (v): v is string => v !== null,
  )
  if (unknownNames.length > 0) {
    return {
      kind: 'advice_incomplete',
      message: `Don't recognize ${unknownNames.map((n) => `"${n}"`).join(' or ')} as a champion name.`,
    }
  }

  if (!rank || !role) {
    const missing = [!rank ? 'rank' : null, !role ? 'role' : null].filter(Boolean).join(' and ')
    return {
      kind: 'advice_incomplete',
      message:
        `Missing ${missing} -- try: /advice ${champA} vs ${champB} ` +
        `${rank ?? '<rank>'} ${role ?? '<role>'}. ` +
        `Valid ranks: ${REAL_RANKS.join(', ')}. Valid roles: ${REAL_ROLES.join(', ')}.`,
    }
  }

  return { kind: 'advice', champA: champA as string, champB: champB as string, rank, role }
}

function parseReport(argsText: string): ParsedCommand {
  const firstSpace = argsText.indexOf(' ')
  const subcommand = (firstSpace === -1 ? argsText : argsText.slice(0, firstSpace)).toLowerCase()
  const message = (firstSpace === -1 ? '' : argsText.slice(firstSpace + 1)).trim()

  const category = matchToken(subcommand, REPORT_CATEGORIES)
  if (!category) {
    return {
      kind: 'report_incomplete',
      message: `Usage: /report <bug|matchup> <message>. Got unrecognized category "${subcommand || '<none>'}".`,
    }
  }
  if (!message) {
    return {
      kind: 'report_incomplete',
      message: `Missing report message -- try: /report ${subcommand} <what happened>`,
    }
  }
  return { kind: 'report', category: REPORT_CATEGORY_MAP[category], message }
}

export function parseSlashCommand(input: string, realChampionNames: string[]): ParsedCommand {
  const trimmed = input.trim()
  const firstSpace = trimmed.indexOf(' ')
  const word = (firstSpace === -1 ? trimmed : trimmed.slice(0, firstSpace)).slice(1).toLowerCase()
  const rest = firstSpace === -1 ? '' : trimmed.slice(firstSpace + 1).trim()

  if (word === 'help') return { kind: 'help' }
  if (word === 'ask') return { kind: 'ask', question: rest }
  if (word === 'advice') return parseAdvice(rest, realChampionNames)
  if (word === 'report') return parseReport(rest)
  return { kind: 'unrecognized', raw: trimmed }
}
