import { useEffect, useMemo, useState } from 'react'
import { imageUrl } from '../api'
import { ISSUE_INFO, SAMPLE_PHOTO_NOTE, issueLabel } from '../labels'
import { api } from '../roundTwoApi'
import type { FixState } from '../roundTwoTypes'
import type { AuditReport, BBox, Issue, IssueType, ReviewStatus } from '../types'

const sevStyle: Record<string, string> = {
  high: 'bg-red-500/15 text-red-400',
  medium: 'bg-amber-500/15 text-amber-400',
  low: 'bg-blue-500/15 text-blue-400',
}
const statusStyle: Record<string, string> = {
  pending: 'text-zinc-400',
  approved: 'text-green-400',
  rejected: 'text-zinc-500 line-through',
}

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

function BoxRect({ box, color, dashed }: { box: BBox; color: string; dashed?: boolean }) {
  return (
    <rect
      x={box.x1}
      y={box.y1}
      width={box.x2 - box.x1}
      height={box.y2 - box.y1}
      fill="none"
      stroke={color}
      strokeWidth={2}
      strokeDasharray={dashed ? '6 4' : undefined}
      vectorEffect="non-scaling-stroke"
    />
  )
}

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
  const [failed, setFailed] = useState<Record<string, boolean>>({})
  const [fixOverride, setFixOverride] = useState<Record<string, FixState>>({})
  const [fixBusy, setFixBusy] = useState(false)
  const [fixErr, setFixErr] = useState<string | null>(null)

  const idx = Math.max(0, sorted.findIndex((i) => i.issue_id === selectedId))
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

  const filterBar = (
    <select
      value={typeFilter}
      onChange={(e) => setTypeFilter(e.target.value)}
      className="w-full border-b border-zinc-800 bg-zinc-900 p-2 text-sm"
    >
      <option value="all">All issue types ({report.issues.length})</option>
      {Object.entries(typeCounts).map(([t, n]) => (
        <option key={t} value={t}>
          {issueLabel(t)} ({n})
        </option>
      ))}
    </select>
  )

  if (!issue) return <div className="text-zinc-400">No issues to review.</div>

  const related = issue.related_image_id
    ? report.images.find((im) => im.image_id === issue.related_image_id)
    : undefined

  const fixAction: string | null =
    issue.fixable === false ? null : issue.fix_action ?? (api.isMock ? MOCK_ACTION[issue.type] ?? null : null)

  const doFix = async (kind: 'apply' | 'undo') => {
    setFixBusy(true)
    setFixErr(null)
    try {
      const r =
        kind === 'apply'
          ? await api.applyFix(reportId, issue.issue_id)
          : await api.undoFix(reportId, issue.issue_id)
      setFixOverride((f) => ({ ...f, [issue.issue_id]: r.fix_status }))
      if (kind === 'apply') setStatus(issue.issue_id, 'approved')
    } catch (e) {
      setFixErr(e instanceof Error ? e.message : 'Fix failed')
    } finally {
      setFixBusy(false)
    }
  }

  return (
    <div className="grid h-[calc(100vh-6.5rem)] grid-cols-[320px_1fr_320px] gap-4">
      {/* Left: ranked list */}
      <div className="overflow-auto rounded-lg border border-zinc-800 bg-zinc-900/50">
        <div className="sticky top-0 z-10">{filterBar}</div>
        {sorted.map((i) => (
          <button
            key={i.issue_id}
            onClick={() => setSelectedId(i.issue_id)}
            className={`block w-full border-b border-zinc-800 p-3 text-left text-sm ${
              i.issue_id === issue.issue_id ? 'bg-zinc-800' : 'hover:bg-zinc-900'
            }`}
          >
            <div className="flex items-center justify-between">
              <span className="font-medium">{i.issue_id}</span>
              <span className={`rounded px-1.5 py-0.5 text-xs ${sevStyle[i.severity]}`}>
                {i.severity}
              </span>
            </div>
            <div className="mt-1 text-xs text-zinc-300">
              {issueLabel(i.type)}
              {i.class_name && <span className="text-zinc-500"> · {i.class_name}</span>}
            </div>
            <div className={`mt-1 text-xs ${statusStyle[i.review_status]}`}>
              {i.review_status} · priority {i.priority_score.toFixed(2)}
              {fixStateOf(i) === 'applied' && <span className="text-cyan-400"> · fixed</span>}
            </div>
          </button>
        ))}
      </div>

      {/* Middle: photo with boxes */}
      <div className="flex flex-col items-center overflow-auto rounded-lg border border-zinc-800 bg-zinc-900/50 p-4">
        {image ? (
          <>
            <div className="relative inline-block max-w-full">
              {!failed[image.image_id] ? (
                <img
                  src={imageUrl(reportId, image.path)}
                  alt={image.path}
                  className="block max-h-[65vh] max-w-full rounded"
                  onError={() => setFailed((f) => ({ ...f, [image.image_id]: true }))}
                />
              ) : (
                <div className="flex aspect-[4/3] w-[480px] max-w-full items-center justify-center rounded bg-zinc-800 text-sm text-zinc-500">
                  Photo not available
                </div>
              )}
              <svg
                className="absolute inset-0 h-full w-full"
                viewBox="0 0 1 1"
                preserveAspectRatio="none"
              >
                {image.annotations.map((a, n) => (
                  <BoxRect key={`a${n}`} box={a.bbox} color="#22c55e" />
                ))}
                {image.predictions.map((p, n) => (
                  <BoxRect key={`p${n}`} box={p.bbox} color="#f97316" dashed />
                ))}
                {issue.bbox && <BoxRect box={issue.bbox} color="#ef4444" />}
                {fixAction && issue.suggested_bbox && (
                  <BoxRect box={issue.suggested_bbox} color="#22d3ee" dashed={!applied} />
                )}
              </svg>
            </div>
            <div className="mt-3 flex flex-wrap justify-center gap-4 text-xs">
              <span className="text-green-400">Green: human label</span>
              <span className="text-orange-400">Orange: AI detection</span>
              <span className="text-red-400">Red: the problem</span>
              {fixAction && issue.suggested_bbox && (
                <span className="text-cyan-400">Cyan: suggested fix</span>
              )}
            </div>
            <div className="mt-1 text-xs text-zinc-500">{image.path}</div>
            <div className="mt-2 max-w-xl text-center text-xs text-amber-300/80">{SAMPLE_PHOTO_NOTE}</div>
          </>
        ) : (
          <div className="text-zinc-500">Image record not found.</div>
        )}
      </div>

      {/* Right: details and buttons */}
      <div className="flex flex-col gap-4 overflow-auto rounded-lg border border-zinc-800 bg-zinc-900/50 p-4">
        <div>
          <div className="text-xs text-zinc-400">Suspected issue</div>
          <div className="text-lg font-semibold">{issueLabel(issue.type)}</div>
          <div className="text-xs text-zinc-500">
            {ISSUE_INFO[issue.type as IssueType]?.source === 'AI' ? 'Found by the AI detector' : 'Found by a rule check'}
            {' - '}
            {ISSUE_INFO[issue.type as IssueType]?.what}
          </div>
        </div>
        <p className="text-sm text-zinc-300">{issue.message}</p>
        <div className="text-sm text-zinc-400">
          Severity: {issue.severity}
          <br />
          Priority: {issue.priority_score.toFixed(2)}
          {issue.confidence != null && (
            <>
              <br />
              AI confidence: {(issue.confidence * 100).toFixed(0)}%
            </>
          )}
          {issue.class_name && (
            <>
              <br />
              Label: {issue.class_name}
            </>
          )}
          {issue.suggested_class && (
            <>
              <br />
              AI suggests: {issue.suggested_class}
            </>
          )}
          {issue.rule_applied && (
            <>
              <br />
              Rule: {issue.rule_applied}
            </>
          )}
          {related && (
            <>
              <br />
              Related photo: {related.path}
            </>
          )}
          <br />
          Status:{' '}
          <span className={statusStyle[issue.review_status]}>{issue.review_status}</span>
        </div>

        {/* Fix panel */}
        {fixAction ? (
          <div className="rounded-md border border-zinc-700 p-3 text-sm">
            <div className="text-xs text-zinc-400">Suggested fix</div>
            <div className="mt-1 text-zinc-200">{fixText(fixAction, issue)}</div>
            {applied ? (
              <div className="mt-3 flex items-center justify-between">
                <span className="rounded bg-cyan-500/15 px-2 py-1 text-xs text-cyan-400">
                  Fix applied
                </span>
                <button
                  onClick={() => doFix('undo')}
                  disabled={fixBusy}
                  className="rounded-md border border-zinc-600 px-3 py-1.5 text-xs hover:bg-zinc-800 disabled:opacity-50"
                >
                  {fixBusy ? 'Undoing…' : 'Undo fix'}
                </button>
              </div>
            ) : (
              <button
                onClick={() => doFix('apply')}
                disabled={fixBusy}
                className="mt-3 w-full rounded-md bg-cyan-600 py-2 text-sm font-medium hover:bg-cyan-500 disabled:opacity-50"
              >
                {fixBusy ? 'Applying…' : 'Apply fix'}
              </button>
            )}
            <div className="mt-2 text-xs text-zinc-500">
              Applying marks this issue approved. Your original dataset is not changed.
            </div>
            {fixErr && <div className="mt-2 text-xs text-red-400">{fixErr}</div>}
          </div>
        ) : (
          <div className="rounded-md border border-zinc-800 p-3 text-xs text-zinc-500">
            No automatic fix for this issue type. It stays unresolved unless you handle it manually.
          </div>
        )}

        <div className="mt-auto flex flex-col gap-2">
          <button
            onClick={() => setStatus(issue.issue_id, 'approved')}
            className="rounded-md bg-green-600 py-2 text-sm font-medium hover:bg-green-500"
          >
            Approve: confirm issue (A)
          </button>
          <button
            onClick={() => setStatus(issue.issue_id, 'rejected')}
            disabled={applied}
            className="rounded-md bg-red-600 py-2 text-sm font-medium hover:bg-red-500 disabled:opacity-40"
          >
            {applied ? 'Undo the fix to reject' : 'Reject: false alarm (R)'}
          </button>
          <button
            onClick={() => setStatus(issue.issue_id, 'pending')}
            disabled={applied}
            className="rounded-md border border-zinc-700 py-2 text-sm hover:bg-zinc-800 disabled:opacity-40"
          >
            Reset
          </button>
          <div className="text-center text-xs text-zinc-500">Keys: A approve · R reject · J next · K previous</div>
        </div>
      </div>
    </div>
  )
}
