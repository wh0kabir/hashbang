import { useEffect, useMemo, useState, type ReactNode } from 'react'
import { ISSUE_INFO, SAMPLE_PHOTO_NOTE, issueLabel } from '../labels'
import { api } from '../roundTwoApi'
import { STATIC_NOTE } from '../api'
import type { FixState } from '../roundTwoTypes'
import type { AuditReport, BBox, Issue, IssueType, ReviewStatus } from '../types'
import DatasetImage from '../ui/DatasetImage'
import { Chip, EmptyState, PageHeader, ReviewChip, SEV_TONE, btn, cx } from '../ui/kit'
import { OVERLAY } from '../ui/tokens'

// Used only in mock mode, when the old backend sends no fix fields.
const MOCK_ACTION: Record<string, string> = {
  missing_annotation: 'add_label',
  wrong_class: 'change_class',
  bad_box_position: 'move_box',
  corrupt_image: 'quarantine_image',
  invalid_annotation: 'quarantine_image',
}

function fixText(action: string, issue: Issue) {
  switch (action) {
    case 'add_label':
      return `Add the AI-detected label${issue.class_name ? ` (${issue.class_name})` : ''}`
    case 'change_class':
      return `Change this label's class to ${issue.suggested_class ?? 'the AI suggestion'}`
    case 'move_box':
      return 'Move this box to the AI-detected position'
    case 'quarantine_image':
      return 'Move this image and its label file to quarantine'
    default:
      return action
  }
}

const pct = (v: number) => `${Math.round(v * 100)}%`
const fmtBox = (b: BBox | null) => (b ? `x ${pct(b.x1)}–${pct(b.x2)}, y ${pct(b.y1)}–${pct(b.y2)}` : 'No box')

// "Original" vs "Suggested", read straight from the issue fields (display only).
function fixSides(action: string, issue: Issue): [ReactNode, ReactNode] {
  switch (action) {
    case 'add_label':
      return ['No box drawn', `A "${issue.class_name ?? 'object'}" box where the AI sees it`]
    case 'change_class':
      return [issue.class_name ?? 'Unknown class', issue.suggested_class ?? 'AI suggestion']
    case 'move_box':
      return [
        `${issue.class_name ?? 'Box'} at ${fmtBox(issue.bbox)}`,
        `${issue.class_name ?? 'Box'} at ${fmtBox(issue.suggested_bbox)}`,
      ]
    case 'quarantine_image':
      return ['Image in the dataset', 'Image and label file moved to quarantine']
    default:
      return ['—', '—']
  }
}

function BoxRect({ box, color, dashed, width = 2 }: { box: BBox; color: string; dashed?: boolean; width?: number }) {
  const common = {
    x: box.x1,
    y: box.y1,
    width: box.x2 - box.x1,
    height: box.y2 - box.y1,
    fill: 'none',
    vectorEffect: 'non-scaling-stroke' as const,
  }
  return (
    <>
      {/* dark halo keeps every box readable on bright and dark photos */}
      <rect {...common} stroke={OVERLAY.halo} strokeWidth={width + 2.5} />
      <rect {...common} stroke={color} strokeWidth={width} strokeDasharray={dashed ? '6 4' : undefined} />
    </>
  )
}

function Swatch({ color, dashed, label }: { color: string; dashed?: boolean; label: string }) {
  return (
    <span className="inline-flex items-center gap-2 text-xs font-medium text-ink">
      <svg width="22" height="10" aria-hidden>
        <line x1="1" y1="5" x2="21" y2="5" stroke={OVERLAY.halo} strokeWidth="5" />
        <line
          x1="1"
          y1="5"
          x2="21"
          y2="5"
          stroke={color}
          strokeWidth="3"
          strokeDasharray={dashed ? '5 3' : undefined}
        />
      </svg>
      {label}
    </span>
  )
}

const SEV_SHORT: Record<string, string> = { high: 'High', medium: 'Medium', low: 'Low' }

interface Props {
  report: AuditReport
  reportId: string
  setStatus: (id: string, status: ReviewStatus) => void
}

export default function Review({ report, reportId, setStatus }: Props) {
  const [typeFilter, setTypeFilter] = useState<string>('all')
  const sorted = useMemo(
    () =>
      report.issues
        .filter((i) => typeFilter === 'all' || i.type === typeFilter)
        .sort((a, b) => b.priority_score - a.priority_score),
    [report.issues, typeFilter],
  )
  const typeCounts = useMemo(() => {
    const c: Record<string, number> = {}
    for (const i of report.issues) c[i.type] = (c[i.type] ?? 0) + 1
    return c
  }, [report.issues])
  const [selectedId, setSelectedId] = useState<string | undefined>(sorted[0]?.issue_id)
  const [fixOverride, setFixOverride] = useState<Record<string, FixState>>({})
  const [fixBusy, setFixBusy] = useState(false)
  const [fixErr, setFixErr] = useState<string | null>(null)

  const idx = Math.max(
    0,
    sorted.findIndex((i) => i.issue_id === selectedId),
  )
  const issue = sorted[idx]
  const image = report.images.find((im) => im.image_id === issue?.image_id)

  const fixStateOf = (i: Issue): FixState => fixOverride[i.issue_id] ?? i.fix_status ?? 'none'
  const fixState: FixState = issue ? fixStateOf(issue) : 'none'
  const applied = fixState === 'applied'

  const move = (d: number) => {
    const next = sorted[Math.min(sorted.length - 1, Math.max(0, idx + d))]
    if (next) setSelectedId(next.issue_id)
  }

  useEffect(() => {
    setFixErr(null)
  }, [selectedId])

  // Keep the selected card in view when moving with J / K.
  useEffect(() => {
    // Scroll only the list, never the page around it.
    const el = issue && document.getElementById(`issue-${issue.issue_id}`)
    const box = el?.parentElement
    if (!el || !box) return
    if (el.offsetTop < box.scrollTop) box.scrollTop = el.offsetTop - 8
    else if (el.offsetTop + el.offsetHeight > box.scrollTop + box.clientHeight)
      box.scrollTop = el.offsetTop + el.offsetHeight - box.clientHeight + 8
  }, [issue])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!issue) return
      const k = e.key.toLowerCase()
      if (k === 'j') move(1)
      else if (k === 'k') move(-1)
      else if (k === 'a') setStatus(issue.issue_id, 'approved')
      else if (k === 'r' && !applied) setStatus(issue.issue_id, 'rejected')
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  })

  const header = (
    <PageHeader
      compact
      title="Review"
      description="Go through suspected issues by priority: compare the human label with the AI, then approve, reject or apply the suggested fix."
      next={{ to: '/gallery', label: 'Gallery' }}
    />
  )

  if (!issue)
    return (
      <div>
        {header}
        <EmptyState title="No suspected issues to review">
          This report has no issues flagged, so there is nothing to decide. Head to Reports to export it.
        </EmptyState>
      </div>
    )

  const related = issue.related_image_id
    ? report.images.find((im) => im.image_id === issue.related_image_id)
    : undefined

  const fixAction: string | null =
    issue.fixable === false ? null : (issue.fix_action ?? (api.isMock ? (MOCK_ACTION[issue.type] ?? null) : null))

  const doFix = async (kind: 'apply' | 'undo') => {
    setFixBusy(true)
    setFixErr(null)
    try {
      const r =
        kind === 'apply' ? await api.applyFix(reportId, issue.issue_id) : await api.undoFix(reportId, issue.issue_id)
      setFixOverride((f) => ({ ...f, [issue.issue_id]: r.fix_status }))
      if (kind === 'apply') setStatus(issue.issue_id, 'approved')
    } catch (e) {
      setFixErr(e instanceof Error ? e.message : 'Fix failed')
    } finally {
      setFixBusy(false)
    }
  }

  const tier = (issue as Issue & { confidence_tier?: string | null }).confidence_tier
  const [origSide, suggSide] = fixAction ? fixSides(fixAction, issue) : ['', '']
  const decided = report.issues.filter((i) => i.review_status !== 'pending').length

  return (
    <div>
      {header}
      <div className="grid h-[calc(100vh-214px)] min-h-[500px] grid-cols-[230px_minmax(0,1fr)_290px] gap-4 min-[1400px]:grid-cols-[280px_minmax(0,1fr)_340px] min-[1400px]:gap-5">
        {/* Left: ranked list */}
        <section aria-label="Suspected issues" className="flex min-h-0 flex-col rounded-[24px] bg-card shadow-card">
          <div className="border-b border-line p-3">
            <select
              value={typeFilter}
              onChange={(e) => setTypeFilter(e.target.value)}
              aria-label="Filter by issue type"
              className="w-full rounded-full border border-line bg-card-alt px-4 py-2 text-sm font-semibold text-ink"
            >
              <option value="all">All issue types ({report.issues.length})</option>
              {Object.entries(typeCounts).map(([t, n]) => (
                <option key={t} value={t}>
                  {issueLabel(t)} ({n})
                </option>
              ))}
            </select>
            <div className="mt-2 px-2 text-xs text-ink-muted tabular">
              {sorted.length} shown · {decided} of {report.issues.length} decided · highest priority first
            </div>
          </div>
          <div className="relative min-h-0 flex-1 space-y-1.5 overflow-auto p-2">
            {sorted.map((i) => {
              const sel = i.issue_id === issue.issue_id
              return (
                <button
                  key={i.issue_id}
                  id={`issue-${i.issue_id}`}
                  onClick={() => setSelectedId(i.issue_id)}
                  aria-current={sel ? 'true' : undefined}
                  className={cx(
                    'block w-full rounded-[16px] p-3 text-left transition-colors',
                    sel ? 'bg-card-alt ring-2 ring-ink' : 'hover:bg-card-alt',
                  )}
                >
                  <div className="flex items-start justify-between gap-2">
                    <span
                      className={cx(
                        'text-sm font-semibold',
                        i.review_status === 'rejected' && 'text-ink-muted line-through',
                      )}
                    >
                      {issueLabel(i.type)}
                    </span>
                    <span className="shrink-0 text-[11px] text-ink-muted tabular">{i.priority_score.toFixed(2)}</span>
                  </div>
                  <div className="mt-0.5 truncate text-xs text-ink-muted">
                    {i.issue_id}
                    {i.class_name && ` · ${i.class_name}`}
                  </div>
                  <div className="mt-2 flex flex-wrap gap-1">
                    <ReviewChip status={i.review_status} />
                    <Chip tone={SEV_TONE[i.severity] ?? 'plain'}>{SEV_SHORT[i.severity] ?? i.severity}</Chip>
                    {fixStateOf(i) === 'applied' && <Chip tone="corrected">Fixed</Chip>}
                  </div>
                </button>
              )
            })}
          </div>
        </section>

        {/* Middle: photo with boxes */}
        <section aria-label="Photo" className="flex min-h-0 min-w-0 flex-col rounded-[24px] bg-card p-5 shadow-card">
          {image ? (
            <>
              <div className="flex min-h-0 flex-1 items-center justify-center rounded-[20px] bg-card-alt p-3">
                <DatasetImage
                  reportId={reportId}
                  path={image.path}
                  imgClassName="max-h-[calc(100vh-380px)] min-h-[200px] max-w-full rounded-[14px] object-contain"
                  frameClassName="aspect-[4/3] w-full max-w-[520px]"
                  overlay={
                    <svg
                      className="pointer-events-none absolute inset-0 h-full w-full"
                      viewBox="0 0 1 1"
                      preserveAspectRatio="none"
                    >
                      {image.annotations.map((a, n) => (
                        <BoxRect key={`a${n}`} box={a.bbox} color={OVERLAY.label} />
                      ))}
                      {image.predictions.map((p, n) => (
                        <BoxRect key={`p${n}`} box={p.bbox} color={OVERLAY.ai} dashed />
                      ))}
                      {issue.bbox && <BoxRect box={issue.bbox} color={OVERLAY.problem} width={3} />}
                      {fixAction && issue.suggested_bbox && (
                        <BoxRect box={issue.suggested_bbox} color={OVERLAY.suggested} dashed={!applied} />
                      )}
                    </svg>
                  }
                />
              </div>
              <div className="mt-4 flex flex-wrap items-center justify-center gap-x-5 gap-y-2">
                <Swatch color={OVERLAY.label} label="Green: human label" />
                <Swatch color={OVERLAY.ai} dashed label="Orange: AI detection" />
                <Swatch color={OVERLAY.problem} label="Red: the problem" />
                {fixAction && issue.suggested_bbox && (
                  <Swatch color={OVERLAY.suggested} dashed label="Cyan: suggested fix" />
                )}
              </div>
              <div className="mt-2 truncate text-center text-xs text-ink-muted" title={image.path}>
                {image.path}
              </div>
              <div className="mx-auto mt-1 max-w-xl text-center text-xs text-ink-muted">{SAMPLE_PHOTO_NOTE}</div>
            </>
          ) : (
            <EmptyState title="Image record not found">
              This issue points to a photo that is not in the report. Skip it with J, or reject it.
            </EmptyState>
          )}
        </section>

        {/* Right: details and buttons */}
        <section aria-label="Decision" className="flex min-h-0 flex-col rounded-[24px] bg-card shadow-card">
          <div className="min-h-0 flex-1 overflow-auto p-5 pb-3">
            <div className="text-xs font-semibold tracking-[0.08em] text-ink-muted uppercase">Suspected issue</div>
            <h2 className="mt-1 text-xl font-semibold">{issueLabel(issue.type)}</h2>
            <div className="mt-2 flex flex-wrap gap-1.5">
              <ReviewChip status={issue.review_status} />
              <Chip tone={SEV_TONE[issue.severity] ?? 'plain'}>
                {SEV_SHORT[issue.severity] ?? issue.severity} severity
              </Chip>
              {tier === 'high' && <Chip tone="blue">High confidence</Chip>}
              {tier === 'review' && <Chip tone="plain">Needs review</Chip>}
            </div>
            <p className="mt-3 text-xs text-ink-muted">
              {ISSUE_INFO[issue.type as IssueType]?.source === 'AI'
                ? 'Found by the AI detector'
                : 'Found by a rule check'}
              {' · '}
              {ISSUE_INFO[issue.type as IssueType]?.what}
            </p>
            <p className="mt-3 text-sm">{issue.message}</p>

            <dl className="mt-4 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 border-t border-line pt-4 text-sm">
              <dt className="text-ink-muted">Priority</dt>
              <dd className="text-right tabular">{issue.priority_score.toFixed(2)}</dd>
              {issue.confidence != null && (
                <>
                  <dt className="text-ink-muted">AI confidence</dt>
                  <dd className="text-right tabular">{(issue.confidence * 100).toFixed(0)}%</dd>
                </>
              )}
              {issue.class_name && (
                <>
                  <dt className="text-ink-muted">Label</dt>
                  <dd className="text-right">{issue.class_name}</dd>
                </>
              )}
              {issue.suggested_class && (
                <>
                  <dt className="text-ink-muted">AI suggests</dt>
                  <dd className="text-right">{issue.suggested_class}</dd>
                </>
              )}
              {issue.rule_applied && (
                <>
                  <dt className="text-ink-muted">Rule</dt>
                  <dd className="text-right break-words">{issue.rule_applied}</dd>
                </>
              )}
              {related && (
                <>
                  <dt className="text-ink-muted">Related photo</dt>
                  <dd className="text-right break-all">{related.path}</dd>
                </>
              )}
            </dl>

            {/* Fix panel */}
            {fixAction ? (
              <div className="mt-4 rounded-[18px] bg-card-alt p-4 text-sm">
                <div className="text-xs font-semibold tracking-[0.06em] text-ink-muted uppercase">Suggested fix</div>
                <div className="mt-1 font-medium">{fixText(fixAction, issue)}</div>
                <div className="mt-3 grid grid-cols-2 gap-2">
                  <div className="rounded-[14px] bg-card p-3">
                    <div className="text-[11px] font-semibold text-ink-muted uppercase">Original</div>
                    <div className="mt-1 text-xs break-words">{origSide}</div>
                  </div>
                  <div className="rounded-[14px] bg-card p-3 ring-1 ring-st-corrected">
                    <div className="text-[11px] font-semibold text-ink-muted uppercase">Suggested</div>
                    <div className="mt-1 text-xs break-words">{suggSide}</div>
                  </div>
                </div>
                {applied ? (
                  <div className="mt-3 flex items-center justify-between gap-2">
                    <Chip tone="corrected">Fix applied</Chip>
                    <button onClick={() => doFix('undo')} disabled={fixBusy || api.isStatic()} className={cx(btn.outline, btn.small)}>
                      {fixBusy ? 'Undoing…' : 'Undo fix'}
                    </button>
                  </div>
                ) : (
                  <button onClick={() => doFix('apply')} disabled={fixBusy || api.isStatic()} className={cx(btn.lime, 'mt-3 w-full')}>
                    {fixBusy ? 'Applying…' : 'Apply fix'}
                  </button>
                )}
                <div className="mt-2 text-xs text-ink-muted">
                  {api.isStatic() ? STATIC_NOTE : 'Applying marks this issue approved. Your original dataset is not changed.'}
                </div>
                {fixErr && <div className="mt-2 text-xs font-medium text-danger-ink">{fixErr}</div>}
              </div>
            ) : (
              <div className="mt-4 rounded-[18px] border border-dashed border-line p-4 text-xs text-ink-muted">
                No automatic fix for this issue type. It stays unresolved unless you handle it manually.
              </div>
            )}
          </div>
          <div className="flex flex-col gap-2 border-t border-line p-4">
            <button onClick={() => setStatus(issue.issue_id, 'approved')} className={btn.primary}>
              Approve: confirm issue (A)
            </button>
            <button
              onClick={() => setStatus(issue.issue_id, 'rejected')}
              disabled={applied}
              className={btn.outline}
            >
              {applied ? 'Undo the fix to reject' : 'Reject: false alarm (R)'}
            </button>
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs text-ink-muted">Keys: A approve · R reject · J next · K previous</span>
              <button
                onClick={() => setStatus(issue.issue_id, 'pending')}
                disabled={applied}
                className={cx(btn.ghost, btn.small, 'shrink-0')}
              >
                Reset
              </button>
            </div>
          </div>
        </section>
      </div>
    </div>
  )
}
