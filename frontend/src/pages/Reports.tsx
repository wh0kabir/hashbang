import { exportUrl } from '../api'
import { api } from '../roundTwoApi'
import type { AuditReport } from '../types'

export default function Reports({ report, reportId }: { report: AuditReport; reportId: string }) {
  const total = report.issues.length
  const count = (s: string) => report.issues.filter((i) => i.review_status === s).length
  const approved = count('approved')
  const rejected = count('rejected')
  const pending = count('pending')
  const reviewedPct = total ? Math.round(((approved + rejected) / total) * 100) : 0

  const Card = ({ label, value, cls }: { label: string; value: number; cls?: string }) => (
    <div className="rounded-lg border border-zinc-800 bg-zinc-900/50 p-4">
      <div className="text-sm text-zinc-400">{label}</div>
      <div className={`mt-1 text-3xl font-semibold ${cls ?? ''}`}>{value}</div>
    </div>
  )

  return (
    <div className="max-w-3xl space-y-6">
      <h1 className="text-xl font-semibold">Reports</h1>

      <div className="grid gap-4 sm:grid-cols-3">
        <Card label="Approved (accepted)" value={approved} cls="text-green-400" />
        <Card label="Rejected (dismissed)" value={rejected} cls="text-red-400" />
        <Card label="Pending" value={pending} />
      </div>

      <div>
        <div className="mb-1 text-sm text-zinc-400">Review progress: {reviewedPct}%</div>
        <div className="h-2 overflow-hidden rounded bg-zinc-800">
          <div className="h-full bg-indigo-500" style={{ width: `${reviewedPct}%` }} />
        </div>
      </div>

      <div className="flex gap-3">
        <a
          href={exportUrl(reportId, 'json')}
          className="rounded-md bg-indigo-600 px-4 py-2 text-sm font-medium hover:bg-indigo-500"
        >
          Download JSON
        </a>
        <a
          href={exportUrl(reportId, 'csv')}
          className="rounded-md border border-zinc-700 px-4 py-2 text-sm hover:bg-zinc-800"
        >
          Download CSV
        </a>
        <a
          href={api.cleanedDatasetUrl(reportId)}
          className="rounded-md bg-emerald-600 px-4 py-2 text-sm font-medium hover:bg-emerald-500"
        >
          Download cleaned dataset
        </a>
      </div>
    </div>
  )
}