import { useCallback, useEffect, useState } from 'react'
import { NavLink, Route, Routes } from 'react-router-dom'
import { BarChart3, ClipboardCheck, FileText, Images, LayoutDashboard, ScanSearch } from 'lucide-react'
import { getReport, listReports, setReview } from './api'
import type { AuditReport, ReportListItem, ReviewStatus } from './types'
import Dashboard from './pages/Dashboard.tsx'
import Acceptance from './pages/Acceptance.tsx'
import Gallery from './pages/Gallery.tsx'
import Overview from './pages/Overview.tsx'
import Review from './pages/Review.tsx'
import Reports from './pages/Reports.tsx'

const nav = [
  { to: '/dashboard', label: 'Dashboard', icon: LayoutDashboard },
  { to: '/overview', label: 'Overview', icon: BarChart3 },
  { to: '/review', label: 'Review', icon: ScanSearch },
  { to: '/gallery', label: 'Gallery', icon: Images },
  { to: '/reports', label: 'Reports', icon: FileText },
  { to: '/acceptance', label: 'Acceptance', icon: ClipboardCheck },
]

function NoReport() {
  return <div className="text-zinc-400">No report loaded. Run an audit from the Dashboard.</div>
}

export default function App() {
  const [reports, setReports] = useState<ReportListItem[]>([])
  const [reportId, setReportId] = useState<string | null>(null)
  const [report, setReport] = useState<AuditReport | null>(null)
  const [error, setError] = useState('')

  const refresh = useCallback(async () => {
    const all = await listReports()
    const real = all.filter((r) => !r.is_mock)
    const list = real.length ? real : all
    list.sort((a, b) => b.created_at.localeCompare(a.created_at))
    setReports(list)
    return list
  }, [])

  const openReport = useCallback(async (id: string) => {
    try {
      setReport(await getReport(id))
      setReportId(id)
      setError('')
    } catch (e) {
      setError(String(e))
    }
  }, [])

  useEffect(() => {
    refresh()
      .then((list) => {
        const pick = list.find((r) => !r.is_mock) ?? list[0]
        if (pick) openReport(pick.id)
      })
      .catch((e) => setError(String(e)))
  }, [refresh, openReport])

  const setStatus = (issueId: string, status: ReviewStatus) => {
    if (!report || !reportId) return
    // functional update: fast key presses (A/R/J) must not overwrite each other with a stale report
    setReport((cur) =>
      cur && {
        ...cur,
        issues: cur.issues.map((i) =>
          i.issue_id === issueId ? { ...i, review_status: status } : i,
        ),
      },
    )
    setReview(reportId, issueId, status).catch((e) => setError(String(e)))
  }

  const isMock = reports.find((r) => r.id === reportId)?.is_mock ?? false

  return (
    <div className="flex h-screen bg-zinc-950 text-zinc-100">
      <aside className="flex w-56 shrink-0 flex-col gap-1 border-r border-zinc-800 p-4">
        <div className="mb-6">
          <div className="text-lg font-semibold">DataLens AI</div>
          <div className="text-xs text-zinc-500">Better Data. Better Models.</div>
        </div>
        {nav.map(({ to, label, icon: Icon }) => (
          <NavLink
            key={to}
            to={to}
            className={({ isActive }) =>
              `flex items-center gap-2 rounded-md px-3 py-2 text-sm ${
                isActive ? 'bg-zinc-800 text-white' : 'text-zinc-400 hover:bg-zinc-900'
              }`
            }
          >
            <Icon size={16} />
            {label}
          </NavLink>
        ))}
      </aside>

      <div className="flex flex-1 flex-col overflow-hidden">
        <header className="flex h-14 items-center justify-between border-b border-zinc-800 px-6">
          <span className="text-sm text-zinc-400">
            {report
              ? `Open report: ${report.dataset.name} · ${report.summary.total_issues} suspected issues · ${report.issues.filter((i) => i.review_status !== 'pending').length} reviewed`
              : 'No report loaded'}
          </span>
          {isMock && (
            <span className="rounded bg-amber-500/15 px-2 py-1 text-xs font-medium text-amber-400">
              MOCK DATA
            </span>
          )}
        </header>

        <main className="flex-1 overflow-auto p-6">
          {error && (
            <div className="mb-4 rounded border border-red-500/40 bg-red-500/10 p-3 text-sm text-red-300">
              {error}
            </div>
          )}
          <Routes>
            <Route
              path="/"
              element={
                <Dashboard
                  reports={reports}
                  activeId={reportId}
                  report={report}
                  openReport={openReport}
                  refresh={refresh}
                />
              }
            />
            <Route
              path="/dashboard"
              element={
                <Dashboard
                  reports={reports}
                  activeId={reportId}
                  report={report}
                  openReport={openReport}
                  refresh={refresh}
                />
              }
            />
            <Route
              path="/overview"
              element={report ? <Overview report={report} /> : <NoReport />}
            />
            <Route
              path="/review"
              element={
                report && reportId ? (
                  <Review report={report} reportId={reportId} setStatus={setStatus} />
                ) : (
                  <NoReport />
                )
              }
            />
            <Route
              path="/gallery"
              element={report && reportId ? <Gallery report={report} reportId={reportId} /> : <NoReport />}
            />
            <Route
              path="/acceptance"
              element={report && reportId ? <Acceptance reportId={reportId} /> : <NoReport />}
            />
            <Route
              path="/reports"
              element={
                report && reportId ? <Reports report={report} reportId={reportId} /> : <NoReport />
              }
            />
          </Routes>
        </main>
      </div>
    </div>
  )
}