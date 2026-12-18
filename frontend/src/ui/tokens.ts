// JS mirror of the CSS tokens in index.css, for places that need literal colours:
// Recharts (SVG attributes cannot read CSS variables reliably) and the review overlay.
// Keep these in step with index.css.
import type { Theme } from './theme'

export const STATUS = {
  pending: '#F5A524',
  approved: '#8B5CF6',
  corrected: '#C8F25A',
  quarantined: '#F2645A',
  teal: '#14B8A6',
} as const

export function chartTokens(theme: Theme) {
  const dark = theme === 'dark'
  return {
    ink: dark ? '#F3F3EF' : '#111111',
    muted: dark ? '#9A9A94' : '#6B6B66',
    line: dark ? '#2A2A2E' : '#E2E2DC',
    card: dark ? '#18181A' : '#FFFFFF',
    cardAlt: dark ? '#1F1F22' : '#F6F6F2',
    blue: dark ? '#6E7BFF' : '#3546F5',
    neutral: dark ? '#6B6B66' : '#A3A39D',
    sev: {
      high: '#F2645A',
      medium: '#F5A524',
      low: dark ? '#6B6B66' : '#A3A39D',
    } as Record<string, string>,
  }
}

// Review overlay. Meaning is fixed: green = human label, orange = AI detection,
// red = the problem, cyan = suggested fix. Shades picked to stay apart from each other
// on busy photos; every box also gets a dark halo so it reads on light and dark images.
export const OVERLAY = {
  label: '#2EE06F',
  ai: '#FF9A1F',
  problem: '#FF3355',
  suggested: '#2FD8F0',
  halo: 'rgba(0,0,0,0.6)',
} as const
