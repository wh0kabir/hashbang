import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, NavLink, Route, Routes } from 'react-router-dom'
import {
  BarChart3, Check, ChevronDown, ClipboardCheck, FileText, Images, LayoutDashboard, Moon, ScanSearch, Sun,
} from 'lucide-react'
import { getReport, listReports, setReview } from './api'
import type { AuditReport, ReportListItem, ReviewStatus } from './types'
import Dashboard from './pages/Dashboard.tsx'
import Acceptance from './pages/Acceptance.tsx'
import Gallery from './pages/Gallery.tsx'
import Overview from './pages/Overview.tsx'
import Review from './pages/Review.tsx'
import Reports from './pages/Reports.tsx'
import { useTheme } from './ui/theme'
import { Dot, EmptyState, ErrorState, SkeletonCards, btn, cx } from './ui/kit'

const groups = [
  {
    title: 'Audit',
    items: [
      { to: '/dashboard', label: 'Dashboard', icon: LayoutDashboard },
      { to: '/overview', label: 'Overview', icon: BarChart3 },
    ],
  },
  {
    title: 'Review',
    items: [
      { to: '/review', label: 'Review', icon: ScanSearch },
      { to: '/gallery', label: 'Gallery', icon: Images },
    ],
  },
  {
    title: 'Deliver',
    items: [
      { to: '/reports', label: 'Reports', icon: FileText },
      { to: '/acceptance', label: 'Acceptance', icon: ClipboardCheck },
    ],
  },
]

function NoReport({ booting }: { booting: boolean }) {
  if (booting) return <SkeletonCards n={3} />
  return (
    <EmptyState
      icon={<LayoutDashboard size={20} />}
      title="No report open yet"
      action={
        <Link to="/dashboard" className={btn.primary}>
          Go to Dashboard
        </Link>
      }
    >
      Run an audit or open a saved report from the Dashboard, then come back here.
    </EmptyState>
  )
}

function ThemeToggle() {
  const { theme, toggle } = useTheme()
  const dark = theme === 'dark'
  return (
    <button
      onClick={toggle}
      className="flex h-10 w-10 items-center justify-center rounded-full bg-card text-ink shadow-card hover:bg-card-alt"
      aria-label={dark ? 'Switch to light theme' : 'Switch to dark theme'}
      title={dark ? 'Light theme' : 'Dark theme'}
    >
      {dark ? <Sun size={18} /> : <Moon size={18} />}
    </button>
  )
}

function ReportSwitcher({
  reports,
  activeId,
  report,
  openReport,
}: {
  reports: ReportListItem[]
  activeId: string | null
  report: AuditReport | null
  openReport: (id: string) => Promise<void>
}) {
  const [open, setOpen] = useState(false)
  const ref = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!open) return
    const onDown = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false)
    }
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false)
    }
    document.addEventListener('mousedown', onDown)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', onDown)
      document.removeEventListener('keydown', onKey)
    }
  }, [open])

  const reviewed = report ? report.issues.filter((i) => i.review_status !== 'pending').length : 0

  return (
    <div ref={ref} className="relative min-w-0">
      <button
        onClick={() => setOpen((o) => !o)}
        disabled={reports.length === 0}
        aria-haspopup="listbox"
        aria-expanded={open}
        className="flex max-w-full items-center gap-3 rounded-full bg-card py-1.5 pr-3 pl-4 text-left shadow-card hover:bg-card-alt disabled:opacity-60"
      >
        <span className="min-w-0">
          <span className="block truncate text-sm font-semibold">{report ? report.dataset.name : 'No report open'}</span>
          {report && (
            <span className="block truncate text-xs text-ink-muted">
              {report.summary.total_issues} suspected issues · {reviewed} reviewed
            </span>
          )}
        </span>
        <ChevronDown size={16} className="shrink-0 text-ink-muted" />
      </button>
      {open && (
        <ul
          role="listbox"
          className="absolute top-full left-0 z-30 mt-2 max-h-96 w-[380px] overflow-auto rounded-[20px] border border-line bg-card p-2 shadow-xl"
        >
          {reports.map((r) => (
            <li key={r.id}>
              <button
                role="option"
                aria-selected={r.id === activeId}
                onClick={async () => {
                  setOpen(false)
                  await openReport(r.id)
                }}
                className="flex w-full items-start gap-3 rounded-[14px] px-3 py-2.5 text-left hover:bg-card-alt"
              >
                <span className="mt-1 w-4 shrink-0">{r.id === activeId && <Check size={16} />}</span>
                <span className="min-w-0">
                  <span className="block truncate text-sm font-semibold">
                    {r.name}
                    {r.is_mock && <span className="ml-2 text-xs font-semibold text-ink-muted">(mock)</span>}
                  </span>
                  <span className="block text-xs text-ink-muted">
                    {r.total_issues} suspected issues · {r.flagged_images}/{r.total_images} images flagged
                  </span>
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

export default function App() {
  const [reports, setReports] = useState<ReportListItem[]>([])
  const [reportId, setReportId] = useState<string | null>(null)
  const [report, setReport] = useState<AuditReport | null>(null)
  const [error, setError] = useState('')
  const [booting, setBooting] = useState(true)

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
        if (pick) return openReport(pick.id)
      })
      .catch((e) => setError(String(e)))
      .finally(() => setBooting(false))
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
  const noReport = <NoReport booting={booting} />
  const dashboard = (
    <Dashboard
      reports={reports}
      activeId={reportId}
      report={report}
      openReport={openReport}
      refresh={refresh}
      booting={booting}
    />
  )

  return (
    <div className="print-shell flex h-screen bg-canvas text-ink">
      <aside className="no-print flex w-[212px] shrink-0 flex-col px-4 py-6">
        <Link to="/dashboard" className="mb-8 block px-3">
          <div className="flex items-center gap-2 text-lg font-bold tracking-tight">
            <span className="flex h-7 w-7 items-center justify-center rounded-full bg-lime text-on-lime">
              <ScanSearch size={15} strokeWidth={2.5} />
            </span>
            DataLens AI
          </div>
          <div className="mt-1 text-xs text-ink-muted">Better Data. Better Models.</div>
        </Link>
        <nav className="flex flex-col gap-6">
          {groups.map((g) => (
            <div key={g.title}>
              <div className="mb-1.5 px-3 text-[11px] font-semibold tracking-[0.08em] text-ink-muted uppercase">
                {g.title}
              </div>
              <div className="flex flex-col gap-0.5">
                {g.items.map(({ to, label, icon: Icon }) => (
                  <NavLink
                    key={to}
                    to={to}
                    className={({ isActive }) =>
                      cx(
                        'flex items-center gap-3 rounded-full px-3 py-2 text-sm font-medium transition-colors',
                        isActive ? 'bg-ink text-canvas' : 'text-ink-muted hover:bg-card hover:text-ink',
                      )
                    }
                  >
                    <Icon size={17} />
                    {label}
                  </NavLink>
                ))}
              </div>
            </div>
          ))}
        </nav>
        <div className="mt-auto px-3 text-xs leading-relaxed text-ink-muted">
          Flags are <em>suspected</em> issues for a person to review.
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col overflow-hidden">
        <header className="no-print flex h-[72px] shrink-0 items-center justify-between gap-4 pr-8 pl-4">
          <ReportSwitcher reports={reports} activeId={reportId} report={report} openReport={openReport} />
          <div className="flex shrink-0 items-center gap-3">
            {isMock && (
              <span className="inline-flex items-center gap-2 rounded-full bg-st-pending/25 px-3 py-1.5 text-xs font-bold tracking-wide text-ink">
                <Dot tone="pending" />
                MOCK DATA
              </span>
            )}
            <ThemeToggle />
          </div>
        </header>

        <main className="flex-1 overflow-auto pt-4 pr-8 pb-12 pl-4">
          <div className="mx-auto max-w-[1360px]">
            {error && (
              <div className="no-print mb-6">
                <ErrorState
                  title="Something went wrong talking to the DataLens server"
                  hint="If you are running locally, start it with: uvicorn server.app:app --port 8000, then reload this page."
                  detail={error}
                />
              </div>
            )}
            <Routes>
              <Route path="/" element={dashboard} />
              <Route path="/dashboard" element={dashboard} />
              <Route path="/overview" element={report ? <Overview report={report} /> : noReport} />
              <Route
                path="/review"
                element={
                  report && reportId ? (
                    <Review report={report} reportId={reportId} setStatus={setStatus} />
                  ) : (
                    noReport
                  )
                }
              />
              <Route
                path="/gallery"
                element={report && reportId ? <Gallery report={report} reportId={reportId} /> : noReport}
              />
              <Route
                path="/acceptance"
                element={report && reportId ? <Acceptance reportId={reportId} /> : noReport}
              />
              <Route
                path="/reports"
                element={report && reportId ? <Reports report={report} reportId={reportId} /> : noReport}
              />
            </Routes>
          </div>
        </main>
      </div>
    </div>
  )
}
