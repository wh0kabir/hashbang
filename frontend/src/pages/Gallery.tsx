import { useCallback, useEffect, useState } from 'react'
import { imageUrl } from '../api'
import { api } from '../roundTwoApi'
import { STATUS_LABEL } from '../roundTwoTypes'
import type { GalleryItem, GalleryResponse, ImageStatus } from '../roundTwoTypes'
import type { AuditReport } from '../types'

const TABS: ImageStatus[] = ['no_issues_flagged', 'pending', 'confirmed', 'corrected', 'quarantined']
const PAGE = 60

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
    no_issues_flagged: 0, pending: 0, confirmed: 0, corrected: 0, quarantined: 0,
  }
  all.forEach((g) => { counts_by_status[g.status] += 1 })
  const filtered = all.filter((g) => g.status === status).sort((a, b) => b.top_priority - a.top_priority)
  return { total: filtered.length, limit: PAGE, offset, counts_by_status, items: filtered.slice(offset, offset + PAGE) }
}

export default function Gallery({ report, reportId }: { report: AuditReport; reportId: string }) {
  const [tab, setTab] = useState<ImageStatus>('pending')
  const [data, setData] = useState<GalleryResponse | null>(null)
  const [items, setItems] = useState<GalleryItem[]>([])
  const [loading, setLoading] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const [failed, setFailed] = useState<Record<string, boolean>>({})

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

  return (
    <div className="space-y-4">
      <h1 className="text-xl font-semibold">Gallery</h1>

      <div className="flex flex-wrap gap-2">
        {TABS.map((t) => (
          <button
            key={t}
            onClick={() => setTab(t)}
            className={`rounded-md px-3 py-1.5 text-sm ${
              t === tab ? 'bg-zinc-800 text-white' : 'text-zinc-400 hover:bg-zinc-900'
            }`}
          >
            {STATUS_LABEL[t]}
            {data ? ` (${data.counts_by_status[t] ?? 0})` : ''}
          </button>
        ))}
      </div>

      {tab === 'no_issues_flagged' && (
        <div className="text-xs text-zinc-500">
          No issues flagged does not mean verified correct. The tool misses some errors.
        </div>
      )}
      {err && <div className="text-sm text-red-400">{err}</div>}

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
        {items.map((it) => (
          <div key={it.image_id} className="overflow-hidden rounded-lg border border-zinc-800 bg-zinc-900/50">
            {failed[it.image_id] ? (
              <div className="flex aspect-[4/3] items-center justify-center bg-zinc-800 text-xs text-zinc-500">
                Photo not available
              </div>
            ) : (
              <img
                src={it.thumb_url || imageUrl(reportId, it.path)}
                alt={it.path}
                loading="lazy"
                className="aspect-[4/3] w-full object-cover"
                onError={() => setFailed((f) => ({ ...f, [it.image_id]: true }))}
              />
            )}
            <div className="space-y-1 p-2 text-xs">
              <div className="truncate text-zinc-300">{it.path.split('/').pop()}</div>
              <div className="flex flex-wrap gap-1 text-zinc-400">
                {it.counts.pending > 0 && <span>{it.counts.pending} pending</span>}
                {it.counts.approved > 0 && <span>{it.counts.approved} approved</span>}
                {it.counts.rejected > 0 && <span>{it.counts.rejected} rejected</span>}
                {it.counts.applied > 0 && <span className="text-cyan-400">{it.counts.applied} fixed</span>}
              </div>
              {it.issue_types.length > 0 && (
                <div className="truncate text-zinc-500">
                  {it.issue_types.map((t) => t.replace(/_/g, ' ')).join(', ')}
                </div>
              )}
            </div>
          </div>
        ))}
      </div>

      {!loading && items.length === 0 && !err && (
        <div className="text-sm text-zinc-500">Nothing in this tab.</div>
      )}
      {loading && <div className="text-sm text-zinc-500">Loading…</div>}
      {data && items.length < data.total && !loading && (
        <button
          onClick={() => load(tab, items.length)}
          className="rounded-md border border-zinc-700 px-4 py-2 text-sm hover:bg-zinc-800"
        >
          Load more
        </button>
      )}
    </div>
  )
}
