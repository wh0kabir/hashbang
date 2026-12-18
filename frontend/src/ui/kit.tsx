// Shared presentational pieces. No data fetching or business rules live here.
import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { AlertTriangle, ArrowRight } from 'lucide-react'

export const cx = (...c: (string | false | null | undefined)[]) => c.filter(Boolean).join(' ')

/* ---------- Buttons (pill shaped) ---------- */
const base =
  'inline-flex items-center justify-center gap-2 rounded-full px-5 py-2.5 text-sm font-semibold transition-colors disabled:cursor-not-allowed disabled:opacity-40'
export const btn = {
  primary: cx(base, 'bg-ink text-canvas hover:opacity-85'),
  lime: cx(base, 'bg-lime text-on-lime hover:brightness-95'),
  outline: cx(base, 'border border-line bg-card text-ink hover:bg-card-alt'),
  ghost: cx(base, 'text-ink-muted hover:bg-card-alt hover:text-ink'),
  small: 'px-3.5 py-1.5 text-xs',
}

/* ---------- Cards ---------- */
export function Card({
  children,
  className,
  tone = 'default',
}: {
  children: ReactNode
  className?: string
  tone?: 'default' | 'alt' | 'hero'
}) {
  const t =
    tone === 'hero'
      ? 'bg-hero text-hero-ink dark:ring-1 dark:ring-line'
      : tone === 'alt'
        ? 'bg-card-alt'
        : 'bg-card shadow-card'
  return <div className={cx('rounded-[24px] p-6', t, className)}>{children}</div>
}

export function CardTitle({ children, aside }: { children: ReactNode; aside?: ReactNode }) {
  return (
    <div className="mb-4 flex items-center justify-between gap-3">
      <h2 className="text-base font-semibold">{children}</h2>
      {aside}
    </div>
  )
}

/* ---------- Page header: title, one sentence, next step ---------- */
export function PageHeader({
  title,
  description,
  next,
  actions,
  compact,
}: {
  title: string
  description: ReactNode
  next?: { to: string; label: string }
  actions?: ReactNode
  compact?: boolean
}) {
  return (
    <header className={cx('flex flex-wrap items-end justify-between gap-4', compact ? 'mb-5' : 'mb-8')}>
      <div className="max-w-2xl">
        <h1 className={cx('leading-tight font-semibold tracking-tight', compact ? 'text-[26px]' : 'text-[34px]')}>
          {title}
        </h1>
        <p className={cx('text-ink-muted', compact ? 'mt-1' : 'mt-2')}>{description}</p>
      </div>
      <div className="no-print flex items-center gap-3">
        {actions}
        {next && (
          <Link
            to={next.to}
            className="inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-sm font-semibold text-ink hover:bg-card"
          >
            Next step: {next.label} <ArrowRight size={16} />
          </Link>
        )}
      </div>
    </header>
  )
}

/* ---------- Chips ---------- */
export type Tone =
  | 'pending'
  | 'approved'
  | 'corrected'
  | 'quarantined'
  | 'neutral'
  | 'teal'
  | 'noflag'
  | 'high'
  | 'medium'
  | 'low'
  | 'blue'
  | 'plain'

// Tinted background + ink text keeps every chip AA in both themes; the dot carries the colour.
const toneBg: Record<Tone, string> = {
  pending: 'bg-st-pending/20',
  approved: 'bg-st-approved/20',
  corrected: 'bg-st-corrected/45 dark:bg-st-corrected/20',
  quarantined: 'bg-st-quarantined/20',
  neutral: 'bg-st-neutral/20',
  teal: 'bg-st-teal/15',
  noflag: 'bg-st-neutral/20',
  high: 'bg-sev-high/20',
  medium: 'bg-sev-medium/20',
  low: 'bg-sev-low/20',
  blue: 'bg-blue/15',
  plain: 'bg-card-alt',
}
const toneDot: Record<Tone, string> = {
  pending: 'bg-st-pending',
  approved: 'bg-st-approved',
  corrected: 'bg-st-corrected ring-1 ring-ink/20',
  quarantined: 'bg-st-quarantined',
  neutral: 'bg-st-neutral',
  teal: 'bg-st-teal',
  noflag: 'bg-st-teal',
  high: 'bg-sev-high',
  medium: 'bg-sev-medium',
  low: 'bg-sev-low',
  blue: 'bg-blue',
  plain: 'bg-ink-muted',
}

export function Dot({ tone, className }: { tone: Tone; className?: string }) {
  return <span aria-hidden className={cx('inline-block h-2 w-2 shrink-0 rounded-full', toneDot[tone], className)} />
}

export function Chip({ tone, children, dot = true }: { tone: Tone; children: ReactNode; dot?: boolean }) {
  return (
    <span
      className={cx(
        'inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-semibold whitespace-nowrap text-ink',
        toneBg[tone],
      )}
    >
      {dot && <Dot tone={tone} />}
      {children}
    </span>
  )
}

export const REVIEW_TONE: Record<string, Tone> = { pending: 'pending', approved: 'approved', rejected: 'neutral' }
export const REVIEW_LABEL: Record<string, string> = { pending: 'Pending', approved: 'Approved', rejected: 'Rejected' }
export const SEV_TONE: Record<string, Tone> = { high: 'high', medium: 'medium', low: 'low' }

export function ReviewChip({ status }: { status: string }) {
  return <Chip tone={REVIEW_TONE[status] ?? 'plain'}>{REVIEW_LABEL[status] ?? status}</Chip>
}
export function SeverityChip({ severity }: { severity: string }) {
  return <Chip tone={SEV_TONE[severity] ?? 'plain'}>{severity[0]?.toUpperCase() + severity.slice(1)} severity</Chip>
}

/* ---------- Stats ---------- */
export function Stat({
  label,
  value,
  sub,
  size = 'lg',
  dot,
}: {
  label: ReactNode
  value: ReactNode
  sub?: ReactNode
  size?: 'md' | 'lg' | 'xl'
  dot?: Tone
}) {
  const sz = size === 'xl' ? 'text-[72px]' : size === 'lg' ? 'text-[52px]' : 'text-[36px]'
  return (
    <div>
      <div className="flex items-center gap-2 text-sm text-ink-muted">
        {dot && <Dot tone={dot} />}
        {label}
      </div>
      <div className={cx('num-display mt-3', sz)}>{value}</div>
      {sub && <div className="mt-2 text-sm text-ink-muted">{sub}</div>}
    </div>
  )
}

/* ---------- Bars with hatched remainder ---------- */
export function SegmentBar({
  segments,
  total,
  className,
  label,
}: {
  segments: { value: number; className: string; title: string }[]
  total: number
  className?: string
  label: string
}) {
  return (
    <div
      role="img"
      aria-label={label}
      className={cx('hatch flex h-4 w-full overflow-hidden rounded-full bg-card-alt', className)}
    >
      {total > 0 &&
        segments.map((s) =>
          s.value > 0 ? (
            <div
              key={s.title}
              title={`${s.title}: ${s.value}`}
              className={cx('h-full first:rounded-l-full', s.className)}
              style={{ width: `${(s.value / total) * 100}%` }}
            />
          ) : null,
        )}
    </div>
  )
}

/* ---------- Loading / empty / error ---------- */
export function Skeleton({ className }: { className?: string }) {
  return <div className={cx('skeleton', className)} />
}

export function SkeletonCards({ n = 3, className }: { n?: number; className?: string }) {
  return (
    <div className={cx('grid gap-5 sm:grid-cols-3', className)} aria-busy="true" aria-label="Loading">
      {Array.from({ length: n }, (_, i) => (
        <div key={i} className="rounded-[24px] bg-card p-6 shadow-card">
          <Skeleton className="h-4 w-1/3" />
          <Skeleton className="mt-5 h-12 w-1/2" />
          <Skeleton className="mt-4 h-3 w-2/3" />
        </div>
      ))}
    </div>
  )
}

export function EmptyState({
  icon,
  title,
  children,
  action,
}: {
  icon?: ReactNode
  title: string
  children?: ReactNode
  action?: ReactNode
}) {
  return (
    <div className="flex flex-col items-center rounded-[24px] border border-dashed border-line bg-card/60 px-6 py-14 text-center">
      {icon && (
        <div className="mb-4 flex h-12 w-12 items-center justify-center rounded-full bg-card-alt text-ink-muted">
          {icon}
        </div>
      )}
      <div className="text-lg font-semibold">{title}</div>
      {children && <div className="mt-1 max-w-md text-ink-muted">{children}</div>}
      {action && <div className="mt-5">{action}</div>}
    </div>
  )
}

// Server errors can arrive as whole HTML pages; show a short plain-text version.
const tidy = (d: string) => {
  const t = d.replace(/<style[\s\S]*?<\/style>/gi, ' ').replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim()
  return t.length > 220 ? `${t.slice(0, 220)}…` : t
}

export function ErrorState({ title, detail, hint }: { title: string; detail?: string; hint: ReactNode }) {
  return (
    <div role="alert" className="flex gap-3 rounded-[20px] border border-sev-high/40 bg-sev-high/10 p-4">
      <AlertTriangle size={18} className="mt-0.5 shrink-0 text-danger-ink" />
      <div className="text-sm">
        <div className="font-semibold">{title}</div>
        <div className="text-ink-muted">{hint}</div>
        {detail && <div className="mt-1 font-mono text-xs break-all text-ink-muted">{tidy(detail)}</div>}
      </div>
    </div>
  )
}

/* Kept wording: shown wherever round-2 numbers come from the mock API. */
export function MockNote() {
  return (
    <div className="inline-flex items-center gap-2 rounded-full bg-st-pending/20 px-3 py-1 text-xs font-semibold text-ink">
      <Dot tone="pending" />
      MOCK DATA: placeholder numbers, do not screenshot for slides.
    </div>
  )
}
