/**
 * Dark palette. Each /advice state has its own color.
 * grey-strong (3.2:1) is only for borders, grey-text (6.4:1) passes AA for text.
 * See contrast.test.ts.
 */
export const colors = {
  bg: '#0A0E16',
  surface: '#10161F',
  border: '#1C2530',
  teal: '#0AC8B9', // primary accent: primary input action + precomputed-hit state
  gold: '#C8AA6E', // secondary accent: wider-rank-fallback state ONLY
  greyStrong: '#5A6472', // muted: borders/icons/chrome for low-confidence states, not body text
  greyText: '#8A95A3', // muted: body text for low-confidence states -- AA-passing
  text: '#E7ECF2',
} as const

export type AdviceStateKind =
  | 'hit'
  | 'wider_rank_fallback'
  | 'abstention'
  | 'archetype_fallback'
  | 'not_precomputed'

/**
 * Color per advice state. The three low-confidence states share grey.
 */
export const ADVICE_STATE_COLOR: Record<AdviceStateKind, string> = {
  hit: colors.teal,
  wider_rank_fallback: colors.gold,
  abstention: colors.greyText,
  archetype_fallback: colors.greyText,
  not_precomputed: colors.greyText,
}

/**
 * Badge text per state, so the state is never shown by color alone.
 */
export const ADVICE_STATE_BADGE_LABEL: Record<AdviceStateKind, string> = {
  hit: 'Matchup Data',
  wider_rank_fallback: 'Nearby Rank',
  abstention: 'Low Data',
  archetype_fallback: 'General Info',
  not_precomputed: 'Not Computed',
}
