import { useState } from 'react'
import { Download, FileJson, FileSpreadsheet, PackageCheck } from 'lucide-react'
import { STATIC_NOTE, exportUrl } from '../api'
import BeforeAfter from '../components/BeforeAfter'
import { api } from '../roundTwoApi'
import type { ExportResult } from '../roundTwoTypes'
import type { AuditReport } from '../types'
import { Card, Dot, ErrorState, MockNote, PageHeader, SegmentBar, Stat, btn, cx } from '../ui/kit'
import { markStep } from '../ui/progress'

export default function Reports({ report, reportId }: { report: AuditReport; reportId: string }) {
  const total = report.issues.length
  const count = (s: string) => report.issues.filter((i) => i.review_status === s).length
  const approved = count('approved')
  const rejected = count('rejected')
  const pending = count('pending')
  const reviewedPct = total ? Math.round(((approved + rejected) / total) * 100) : 0
  const [busy, setBusy] = useState(false)
  const [exported, setExported] = useState<ExportResult | null>(null)
  const [exportErr, setExportErr] = useState<string | null>(null)

  async function handleExport() {
    setBusy(true)
    setExportErr(null)
    try {
      const r = await api.exportDataset(reportId, 'corrected')
      setExported(r)
      if (!api.isMock) markStep(reportId, 'exported')
      if (!api.isMock) window.location.assign(r.download_url)
    } catch (e) {
      setExportErr(e instanceof Error ? e.message : 'Export failed')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div>
      <PageHeader
        title="Reports"
        description="Where the review stands, downloads for the report and the dataset, and a re-audit of the corrected labels."
        next={{ to: '/acceptance', label: 'Acceptance' }}
      />

      <div className="mb-5 grid gap-5 sm:grid-cols-3">
        <Card>
          <Stat label="Approved (accepted)" dot="approved" value={approved} />
        </Card>
        <Card>
          <Stat label="Rejected (dismissed)" dot="neutral" value={rejected} />
        </Card>
        <Card>
          <Stat label="Pending" dot="pending" value={pending} />
        </Card>
      </div>

      <Card className="mb-10">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <div className="text-sm text-ink-muted">Review progress</div>
          <div className="text-sm text-ink-muted tabular">
            {approved + rejected} of {total} suspected issues decided
          </div>
        </div>
        <div className="num-display mt-2 text-[48px]">
          {reviewedPct}
          <span className="text-[26px] text-ink-muted">%</span>
        </div>
        <SegmentBar
          className="mt-4 h-5"
          total={total}
          label={`${approved} approved, ${rejected} rejected, ${pending} pending`}
          segments={[
            { value: approved, className: 'bg-st-approved', title: 'Approved' },
            { value: rejected, className: 'bg-st-neutral', title: 'Rejected' },
          ]}
        />
        <div className="mt-3 flex flex-wrap gap-x-5 gap-y-1 text-xs text-ink-muted">
          <span className="inline-flex items-center gap-1.5">
            <Dot tone="approved" /> Approved
          </span>
          <span className="inline-flex items-center gap-1.5">
            <Dot tone="neutral" /> Rejected
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="hatch inline-block h-2.5 w-4 rounded-full border border-line" /> Pending (hatched)
          </span>
        </div>
      </Card>

      <section className="mb-10">
        <h2 className="mb-1 text-xl font-semibold">Export</h2>
        <p className="mb-4 text-ink-muted">
          Download the audit report, or a copy of the dataset with your applied fixes. Your original dataset is not
          changed.
        </p>
        <div className="grid gap-5 md:grid-cols-3">
          <Card className="flex flex-col">
            <FileJson size={22} className="text-ink-muted" />
            <div className="mt-3 font-semibold">Report as JSON</div>
            <p className="mt-1 mb-5 text-sm text-ink-muted">
              The full audit report with every suspected issue and decision.
            </p>
            <a
              href={exportUrl(reportId, 'json')}
              onClick={() => markStep(reportId, 'exported')}
              className={cx(btn.outline, 'mt-auto')}
            >
              <Download size={16} /> Download JSON
            </a>
          </Card>
          <Card className="flex flex-col">
            <FileSpreadsheet size={22} className="text-ink-muted" />
            <div className="mt-3 font-semibold">Issue list as CSV</div>
            <p className="mt-1 mb-5 text-sm text-ink-muted">One row per suspected issue, ready for a spreadsheet.</p>
            <a
              href={exportUrl(reportId, 'csv')}
              onClick={() => markStep(reportId, 'exported')}
              className={cx(btn.outline, 'mt-auto')}
            >
              <Download size={16} /> Download CSV
            </a>
          </Card>
          <Card tone="hero" className="flex flex-col">
            <PackageCheck size={22} className="text-hero-muted" />
            <div className="mt-3 font-semibold">Cleaned dataset (ZIP)</div>
            <p className="mt-1 mb-5 text-sm text-hero-muted">
              YOLO folder with applied fixes and quarantined images moved out.
            </p>
            <button onClick={handleExport} disabled={busy || api.isStatic()} className={cx(btn.lime, 'mt-auto')}>
              <Download size={16} /> {busy ? 'Building ZIP…' : 'Download cleaned dataset'}
            </button>
            {api.isStatic() && <p className="mt-2 text-xs text-hero-muted">{STATIC_NOTE}</p>}
          </Card>
        </div>
        {api.isMock && (
          <div className="mt-4">
            <MockNote />
          </div>
        )}
        {exportErr && (
          <div className="mt-4">
            <ErrorState
              title="The dataset export did not finish"
              hint="Check that the DataLens server is running, then try the download again."
              detail={exportErr}
            />
          </div>
        )}
        {exported && (
          <div className="mt-4 rounded-[18px] bg-card-alt p-4 text-sm">
            <span className="font-semibold">{exported.filename}</span>
            <span className="text-ink-muted">
              : {exported.counts.labels_changed} labels changed, {exported.counts.quarantined_images} quarantined,{' '}
              {exported.counts.unresolved_issues} unresolved.
            </span>
          </div>
        )}
      </section>

      <BeforeAfter reportId={reportId} />
    </div>
  )
}
