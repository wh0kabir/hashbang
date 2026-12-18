import { useEffect, useState, type ReactNode } from 'react'
import { Download, Printer } from 'lucide-react'
import { api } from '../roundTwoApi'
import type { Acceptance as AcceptanceData } from '../roundTwoTypes'
import { ErrorState, MockNote, PageHeader, Skeleton, btn } from '../ui/kit'

const label = (s: string) => s.replace(/_/g, ' ')

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="print-avoid-break border-t border-line py-6">
      <h2 className="mb-3 text-xs font-semibold tracking-[0.08em] text-ink-muted uppercase">{title}</h2>
      <div className="space-y-1.5 text-[15px]">{children}</div>
    </section>
  )
}
const Row = ({ k, v }: { k: string; v: ReactNode }) => (
  <div className="flex justify-between gap-6 border-b border-dashed border-line/70 pb-1.5 last:border-0">
    <span className="text-ink-muted first-letter:uppercase">{k}</span>
    <span className="text-right font-medium tabular">{v}</span>
  </div>
)
const Breakdown = ({ data }: { data: Record<string, number> }) => (
  <>
    {Object.entries(data).map(([k, v]) => (
      <Row key={k} k={label(k)} v={v} />
    ))}
  </>
)

function KeyFigure({ k, v }: { k: string; v: ReactNode }) {
  return (
    <div>
      <div className="text-xs text-ink-muted">{k}</div>
      <div className="num-display mt-2 text-[40px]">{v}</div>
    </div>
  )
}

export default function Acceptance({ reportId }: { reportId: string }) {
  const [d, setD] = useState<AcceptanceData | null>(null)
  const [err, setErr] = useState<string | null>(null)

  useEffect(() => {
    setErr(null)
    api
      .acceptance(reportId)
      .then(setD)
      .catch((e) => setErr(e instanceof Error ? e.message : 'Failed'))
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

  const header = (
    <PageHeader
      title="Acceptance"
      description="A one-page record of the rules used, the review decisions, the fixes and what is still unresolved, ready to print or hand over."
      next={{ to: '/dashboard', label: 'Start a new audit' }}
      actions={
        d && (
          <>
            <button onClick={() => window.print()} className={btn.outline}>
              <Printer size={16} /> Print
            </button>
            <button onClick={download} className={btn.outline}>
              <Download size={16} /> Download JSON
            </button>
          </>
        )
      }
    />
  )

  if (err)
    return (
      <div className="mx-auto max-w-[900px]">
        {header}
        <ErrorState
          title="The acceptance report could not be loaded"
          hint="Check that the DataLens server is running and this report has been reviewed, then reload the page."
          detail={err}
        />
      </div>
    )

  if (!d)
    return (
      <div className="mx-auto max-w-[900px]">
        {header}
        <div
          className="rounded-[24px] bg-card p-10 shadow-card"
          aria-busy="true"
          aria-label="Loading"
        >
          <Skeleton className="h-8 w-1/2" />
          <Skeleton className="mt-3 h-4 w-1/3" />
          <div className="mt-10 grid grid-cols-4 gap-6">
            {[0, 1, 2, 3].map((i) => (
              <Skeleton key={i} className="h-16" />
            ))}
          </div>
          {[0, 1, 2].map((i) => (
            <Skeleton key={i} className="mt-8 h-24" />
          ))}
        </div>
      </div>
    )

  return (
    <div className="mx-auto max-w-[900px]">
      <div className="no-print">{header}</div>
      {api.isMock && (
        <div className="mb-4">
          <MockNote />
        </div>
      )}

      <article className="rounded-[24px] bg-card px-10 py-10 shadow-card print:max-w-none print:rounded-none print:p-0">
        <header className="pb-6">
          <div className="text-xs font-semibold tracking-[0.08em] text-ink-muted uppercase">
            DataLens AI · Acceptance report
          </div>
          <h1 className="mt-2 text-[32px] leading-tight font-semibold tracking-tight">{d.dataset.name}</h1>
          <div className="mt-1 text-sm text-ink-muted">
            Generated {new Date(d.generated_at).toLocaleString()} · Report {d.report_id}
          </div>
        </header>

        <div className="print-avoid-break grid grid-cols-2 gap-6 border-t border-line py-6 sm:grid-cols-4">
          <KeyFigure k="Suspected issues" v={d.review.total_issues} />
          <KeyFigure
            k="Review coverage"
            v={
              <>
                {d.review.coverage_pct}
                <span className="text-[22px] text-ink-muted">%</span>
              </>
            }
          />
          <KeyFigure k="Fixes applied" v={d.corrections.applied} />
          <KeyFigure k="Unresolved" v={d.unresolved.count} />
        </div>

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

        <div className="grid gap-x-10 sm:grid-cols-2">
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
        </div>

        <div className="grid gap-x-10 sm:grid-cols-2">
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
        </div>

        {d.verification?.available && (
          <Section title="Independent check">
            <p className="mb-2 text-sm text-ink-muted">{d.verification.method}</p>
            <Row k="Planted errors" v={d.verification.planted_errors} />
            <Row k="Fixed correctly" v={d.verification.fixed_correctly} />
            <Row k="Still wrong" v={d.verification.still_wrong} />
            <Row k="Wrongly changed" v={d.verification.wrongly_changed} />
          </Section>
        )}

        <Section title="Limits">
          <ul className="list-disc space-y-1.5 pl-5 text-ink">
            {d.limits.map((l) => (
              <li key={l}>{l}</li>
            ))}
          </ul>
        </Section>
      </article>
    </div>
  )
}
