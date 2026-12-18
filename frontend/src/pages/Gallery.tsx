import { useCallback, useEffect, useState } from 'react'
import { Images } from 'lucide-react'
import { issueLabel } from '../labels'
import { api } from '../roundTwoApi'
import { STATUS_LABEL } from '../roundTwoTypes'
import type { GalleryItem, GalleryResponse, ImageStatus } from '../roundTwoTypes'
import type { AuditReport } from '../types'
import DatasetImage from '../ui/DatasetImage'
import { Chip, Dot, EmptyState, ErrorState, PageHeader, Skeleton, btn, cx, type Tone } from '../ui/kit'

const TABS: ImageStatus[] = ['no_issues_flagged', 'pending', 'confirmed', 'corrected', 'quarantined']
const PAGE = 60

const TONE: Record<ImageStatus, Tone> = {
  no_issues_flagged: 'noflag',
  pending: 'pending',
  confirmed: 'approved',
  corrected: 'corrected',
  quarantined: 'quarantined',
}

const EMPTY: Record<ImageStatus, string> = {
  no_issues_flagged: 'Images the audit did not flag at all will appear here.',
  pending: 'Images with suspected issues still waiting for a decision will appear here.',
  confirmed: 'Images where a reviewer approved a suspected issue without applying a fix will appear here.',
  corrected: 'Images where a reviewer applied a suggested fix will appear here.',
  quarantined: 'Images moved to quarantine by a fix will appear here.',
}

// Mock mode only: builds the gallery from the loaded report using the contract's status rules.
function localGallery(report: AuditReport, status: ImageStatus, offset: number): GalleryResponse {
  const all: GalleryItem[] = report.images.map((im) => {
    const iss = report.issues.filter((i) => i.image_id === im.image_id)
    const counts = {
      pending: iss.filter((i) => i.review_status === 'pending').length,
      approved: iss.filter((i) => i.review_status === 'approved').length,
      rejected: iss.filter((i) => i.review_status === 'rejected').length,
      applied: iss.filter((i) => i.fix_status === 'applied').length,
    }
    let st: ImageStatus
    if (iss.some((i) => i.fix_action === 'quarantine_image' && i.fix_status === 'applied')) st = 'quarantined'
    else if (counts.pending) st = 'pending'
    else if (counts.applied) st = 'corrected'
    else if (counts.approved) st = 'confirmed'
    else st = 'no_issues_flagged'
    return {
      image_id: im.image_id,
      path: im.path,
      thumb_url: '',
      width: im.width ?? 0,
      height: im.height ?? 0,
      status: st,
      counts,
      issue_types: [...new Set(iss.map((i) => i.type))],
      top_priority: Math.max(0, ...iss.map((i) => i.priority_score)),
    }
  })
  const counts_by_status: Record<ImageStatus, number> = {
    no_issues_flagged: 0,
    pending: 0,
    confirmed: 0,
    corrected: 0,
    quarantined: 0,
  }
  all.forEach((g) => {
    counts_by_status[g.status] += 1
  })
  const filtered = all.filter((g) => g.status === status).sort((a, b) => b.top_priority - a.top_priority)
  return { total: filtered.length, limit: PAGE, offset, counts_by_status, items: filtered.slice(offset, offset + PAGE) }
}

export default function Gallery({ report, reportId }: { report: AuditReport; reportId: string }) {
  const [tab, setTab] = useState<ImageStatus>('pending')
  const [data, setData] = useState<GalleryResponse | null>(null)
  const [items, setItems] = useState<GalleryItem[]>([])
  const [loading, setLoading] = useState(false)
  const [err, setErr] = useState<string | null>(null)

  const load = useCallback(
    async (status: ImageStatus, offset: number) => {
      setLoading(true)
      setErr(null)
      try {
        const r = api.isMock
          ? localGallery(report, status, offset)
          : await api.gallery(reportId, `?status=${status}&limit=${PAGE}&offset=${offset}`)
        setData(r)
        setItems((prev) => (offset === 0 ? r.items : [...prev, ...r.items]))
      } catch (e) {
        setErr(e instanceof Error ? e.message : 'Could not load gallery')
      } finally {
        setLoading(false)
      }
    },
    [report, reportId],
  )

  useEffect(() => {
    load(tab, 0)
  }, [tab, load])

  const firstLoad = loading && items.length === 0

  return (
    <div>
      <PageHeader
        title="Gallery"
        description="Every image in the report, grouped by where it stands in the review."
        next={{ to: '/reports', label: 'Reports' }}
      />

      <div role="tablist" aria-label="Image status" className="mb-4 flex flex-wrap gap-2">
        {TABS.map((t) => {
          const active = t === tab
          return (
            <button
              key={t}
              role="tab"
              aria-selected={active}
              onClick={() => setTab(t)}
              className={cx(
                'inline-flex items-center gap-2 rounded-full py-2 pr-2 pl-4 text-sm font-semibold transition-colors',
                active
                  ? 'bg-card text-ink shadow-card ring-2 ring-ink'
                  : 'bg-card/60 text-ink-muted hover:bg-card hover:text-ink',
              )}
            >
              <Dot tone={TONE[t]} />
              {STATUS_LABEL[t]}
              <Chip tone={TONE[t]} dot={false}>
                <span className="tabular">{data ? (data.counts_by_status[t] ?? 0) : '–'}</span>
              </Chip>
            </button>
          )
        })}
      </div>

      {tab === 'no_issues_flagged' && (
        <div className="mb-4 px-1 text-sm text-ink-muted">
          No issues flagged does not mean verified correct. The tool misses some errors.
        </div>
      )}
      {api.isMock && (
        <div className="mb-4 px-1 text-xs text-ink-muted">
          Mock mode: this gallery is built in the browser from the open report.
        </div>
      )}
      {err && (
        <div className="mb-4">
          <ErrorState
            title="The gallery could not be loaded"
            hint="Check that the DataLens server is running, then pick the tab again."
            detail={err}
          />
        </div>
      )}

      {firstLoad ? (
        <div className="grid grid-cols-2 gap-5 md:grid-cols-3 xl:grid-cols-4" aria-busy="true" aria-label="Loading">
          {Array.from({ length: 8 }, (_, i) => (
            <div key={i} className="rounded-[24px] bg-card p-3 shadow-card">
              <Skeleton className="aspect-[4/3] w-full rounded-[16px]" />
              <Skeleton className="mt-3 h-4 w-2/3" />
              <Skeleton className="mt-2 h-4 w-1/3" />
            </div>
          ))}
        </div>
      ) : !loading && items.length === 0 && !err ? (
        <EmptyState icon={<Images size={20} />} title={`No images in “${STATUS_LABEL[tab]}”`}>
          {EMPTY[tab]}
        </EmptyState>
      ) : (
        <div className="grid grid-cols-2 gap-5 md:grid-cols-3 xl:grid-cols-4">
          {items.map((it) => (
            <article key={it.image_id} className="rounded-[24px] bg-card p-3 shadow-card">
              <DatasetImage
                reportId={reportId}
                path={it.path}
                primarySrc={it.thumb_url || undefined}
                lazy
                wrapClassName="block"
                imgClassName="aspect-[4/3] w-full rounded-[16px] bg-card-alt object-cover"
                frameClassName="aspect-[4/3] w-full"
              />
              <div className="px-1 pt-3 pb-1">
                <div className="truncate text-sm font-semibold" title={it.path}>
                  {it.path.split('/').pop()}
                </div>
                <div className="mt-1 flex flex-wrap gap-x-2 text-xs text-ink-muted tabular">
                  {it.counts.pending > 0 && <span>{it.counts.pending} pending</span>}
                  {it.counts.approved > 0 && <span>{it.counts.approved} approved</span>}
                  {it.counts.rejected > 0 && <span>{it.counts.rejected} rejected</span>}
                  {it.counts.applied > 0 && <span>{it.counts.applied} fixed</span>}
                </div>
                <div className="mt-2 flex flex-wrap gap-1">
                  <Chip tone={TONE[it.status]}>{STATUS_LABEL[it.status]}</Chip>
                  {it.issue_types.map((t) => (
                    <Chip key={t} tone="plain" dot={false}>
                      {issueLabel(t)}
                    </Chip>
                  ))}
                </div>
              </div>
            </article>
          ))}
        </div>
      )}

      {loading && items.length > 0 && <div className="mt-6 text-center text-sm text-ink-muted">Loading more…</div>}
      {data && items.length < data.total && !loading && (
        <div className="mt-8 text-center">
          <button onClick={() => load(tab, items.length)} className={btn.outline}>
            Load more ({data.total - items.length} left)
          </button>
        </div>
      )}
    </div>
  )
}
