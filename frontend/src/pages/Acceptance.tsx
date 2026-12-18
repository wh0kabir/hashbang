import { useEffect, useState, type ReactNode } from 'react'
import { api } from '../roundTwoApi'
import type { Acceptance as AcceptanceData } from '../roundTwoTypes'

const label = (s: string) => s.replace(/_/g, ' ')

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="rounded-lg border border-zinc-800 bg-zinc-900/50 p-4">
      <div className="mb-2 text-sm font-medium text-zinc-200">{title}</div>
      <div className="space-y-1 text-sm text-zinc-400">{children}</div>
    </div>
  )
}
const Row = ({ k, v }: { k: string; v: ReactNode }) => (
  <div className="flex justify-between gap-4">
    <span>{k}</span>
    <span className="text-right text-zinc-200">{v}</span>
  </div>
)
const Breakdown = ({ data }: { data: Record<string, number> }) => (
  <>
    {Object.entries(data).map(([k, v]) => (
      <Row key={k} k={label(k)} v={v} />
    ))}
  </>
)

export default function Acceptance({ reportId }: { reportId: string }) {
  const [d, setD] = useState<AcceptanceData | null>(null)
  const [err, setErr] = useState<string | null>(null)

  useEffect(() => {
    setErr(null)
    api.acceptance(reportId).then(setD).catch((e) => setErr(e instanceof Error ? e.message : 'Failed'))
  }, [reportId])

  const download = () => {
    if (!d) return
    const blob = new Blob([JSON.stringify(d, null, 2)], { type: 'application/json' })
    const a = document.createElement('a')
    a.href = URL.createObjectURL(blob)
    a.download = `acceptance_${reportId}.json`
    a.click()
    URL.revokeObjectURL(a.href)
  }

  if (err) return <div className="text-sm text-red-400">{err}</div>
  if (!d) return <div className="text-sm text-zinc-500">Loading…</div>

  return (
    <div className="max-w-3xl space-y-4">
      <div className="flex items-center justify-between">
        <h1 className="text-xl font-semibold">Acceptance report</h1>
        <button onClick={download} className="rounded-md border border-zinc-600 px-3 py-1.5 text-sm hover:bg-zinc-800">
          Download JSON
        </button>
      </div>
      {api.isMock && (
        <div className="text-xs text-amber-400">MOCK DATA: placeholder numbers, do not screenshot for slides.</div>
      )}
      <div className="text-xs text-zinc-500">Generated {new Date(d.generated_at).toLocaleString()}</div>

      <Section title="Dataset and rules used">
        <Row k="Dataset" v={d.dataset.name} />
        <Row k="Images / annotations" v={`${d.dataset.num_images} / ${d.dataset.num_annotations}`} />
        <Row k="Profile" v={d.profile.name} />
        <Row k="Allowed classes" v={d.profile.allowed_classes ? d.profile.allowed_classes.join(', ') : 'all'} />
        <Row k="Min box size" v={`${d.profile.min_box_pixels} px`} />
        <Row k="Images with no labels" v={d.profile.empty_label_policy === 'flag' ? 'flagged' : 'allowed'} />
        <Row k="AI confidence" v={d.profile.ai_confidence} />
        <Row k="Model" v={`${d.model.name} (${d.model.weights}), flag threshold ${d.model.flag_threshold}`} />
      </Section>

      <Section title="Review">
        <Row k="Suspected issues" v={d.review.total_issues} />
        <Row k="Approved" v={d.review.approved} />
        <Row k="Rejected" v={d.review.rejected} />
        <Row k="Pending" v={d.review.pending} />
        <Row k="Review coverage" v={`${d.review.coverage_pct}%`} />
      </Section>

      <Section title="Corrections">
        <Row k="Applied" v={d.corrections.applied} />
        <Row k="Undone" v={d.corrections.undone} />
        <Breakdown data={d.corrections.by_action} />
      </Section>

      <Section title="Unresolved">
        <Row k="Total" v={d.unresolved.count} />
        <Breakdown data={d.unresolved.by_type} />
      </Section>

      {d.compare && (
        <Section title="Re-audit (same model, not independent proof)">
          <Row k="Resolved" v={d.compare.issue_changes.resolved} />
          <Row k="Remaining" v={d.compare.issue_changes.remaining} />
          <Row k="Newly introduced" v={d.compare.issue_changes.newly_introduced} />
        </Section>
      )}

      {d.verification?.available && (
        <Section title="Independent check">
          <div className="text-xs">{d.verification.method}</div>
          <Row k="Planted errors" v={d.verification.planted_errors} />
          <Row k="Fixed correctly" v={d.verification.fixed_correctly} />
          <Row k="Still wrong" v={d.verification.still_wrong} />
          <Row k="Wrongly changed" v={d.verification.wrongly_changed} />
        </Section>
      )}

      <Section title="Limits">
        <ul className="list-disc space-y-1 pl-5">
          {d.limits.map((l) => (
            <li key={l}>{l}</li>
          ))}
        </ul>
      </Section>
    </div>
  )
}
