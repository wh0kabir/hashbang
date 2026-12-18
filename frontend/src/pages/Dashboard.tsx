import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { ArrowRight, Bot, Check, CheckCircle2, Database, Info, ListChecks, Play, ScanSearch } from 'lucide-react'
import { getJob, listDatasets, startAudit } from '../api'
import { ISSUE_INFO, SAMPLE_PHOTO_NOTE } from '../labels'
import { api } from '../roundTwoApi'
import ProfileForm, { DEFAULT_PROFILE } from '../components/ProfileForm'
import type { AuditProfile } from '../roundTwoTypes'
import type { AuditReport, DatasetListItem, IssueType, ReportListItem } from '../types'
import { Card, CardTitle, EmptyState, ErrorState, PageHeader, SegmentBar, Skeleton, Stat, btn, cx } from '../ui/kit'
import { hasStep } from '../ui/progress'

interface Props {
  reports: ReportListItem[]
  activeId: string | null
  report: AuditReport | null
  openReport: (id: string) => Promise<void>
  refresh: () => Promise<unknown>
  booting?: boolean
}

const RULE_TYPES = Object.keys(ISSUE_INFO).filter((t) => ISSUE_INFO[t as IssueType].source === 'Rules') as IssueType[]
const AI_TYPES = Object.keys(ISSUE_INFO).filter((t) => ISSUE_INFO[t as IssueType].source === 'AI') as IssueType[]
const STATIC_MODE = import.meta.env.VITE_MOCK === '1'

function CheckList({ types, enabled }: { types: IssueType[]; enabled: boolean }) {
  return (
    <ul className="space-y-2.5">
      {types.map((t) => (
        <li key={t} className={cx('flex gap-2.5 text-sm', !enabled && 'opacity-45')}>
          <CheckCircle2 size={17} className="mt-0.5 shrink-0 text-ink-muted" />
          <span>
            <span className="font-semibold">{ISSUE_INFO[t].label}</span>
            <span className="text-ink-muted"> · {ISSUE_INFO[t].what}</span>
          </span>
        </li>
      ))}
    </ul>
  )
}

type StepState = 'done' | 'current' | 'todo'

function WorkflowStrip({ report, reportId }: { report: AuditReport | null; reportId: string | null }) {
  const total = report?.issues.length ?? 0
  const pending = report?.issues.filter((i) => i.review_status === 'pending').length ?? 0
  const doneFlags = [
    !!report,
    !!report,
    !!report && pending === 0,
    !!reportId && hasStep(reportId, 'exported'),
    !!reportId && hasStep(reportId, 'reaudited'),
  ]
  const firstOpen = doneFlags.findIndex((d) => !d)
  const steps: { label: string; hint: string; to: string }[] = [
    { label: 'Set rules', hint: 'Choose the audit profile', to: '/dashboard#run-audit' },
    { label: 'Run audit', hint: 'Rules + AI checks', to: '/dashboard#run-audit' },
    {
      label: 'Review',
      hint: report ? `${total - pending} of ${total} decided` : 'Approve or reject',
      to: '/review',
    },
    { label: 'Export', hint: 'Report + cleaned dataset', to: '/reports' },
    { label: 'Re-audit', hint: 'Check the corrected labels', to: '/reports' },
  ]

  return (
    <ol className="mb-6 grid grid-cols-5 gap-2 rounded-[24px] bg-card p-2 shadow-card">
      {steps.map((s, i) => {
        const state: StepState = doneFlags[i] ? 'done' : i === firstOpen ? 'current' : 'todo'
        const inner = (
          <>
            <span
              className={cx(
                'flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-sm font-bold',
                state === 'done' && 'bg-lime text-on-lime',
                state === 'current' && 'bg-ink text-canvas',
                state === 'todo' && 'hatch border border-line text-ink-muted',
              )}
            >
              {state === 'done' ? <Check size={16} strokeWidth={3} /> : i + 1}
            </span>
            <span className="min-w-0">
              <span className="block truncate text-sm font-semibold">{s.label}</span>
              <span className="block truncate text-xs text-ink-muted">
                {state === 'done' ? 'Done' : state === 'current' ? `Next: ${s.hint}` : s.hint}
              </span>
            </span>
          </>
        )
        const cls = cx(
          'flex items-center gap-3 rounded-[18px] px-3 py-2.5',
          state === 'current' ? 'bg-card-alt' : 'hover:bg-card-alt',
        )
        return (
          <li key={s.label}>
            {s.to.startsWith('/dashboard#') ? (
              <a
                href="#run-audit-card"
                onClick={(e) => {
                  e.preventDefault()
                  document.getElementById('run-audit-card')?.scrollIntoView({ behavior: 'smooth', block: 'start' })
                }}
                className={cls}
                aria-current={state === 'current' ? 'step' : undefined}
              >
                {inner}
              </a>
            ) : (
              <Link to={s.to} className={cls} aria-current={state === 'current' ? 'step' : undefined}>
                {inner}
              </Link>
            )}
          </li>
        )
      })}
    </ol>
  )
}

export default function Dashboard({ reports, activeId, report, openReport, refresh, booting }: Props) {
  const nav = useNavigate()
  const [datasets, setDatasets] = useState<DatasetListItem[]>([])
  const [datasetsLoaded, setDatasetsLoaded] = useState(false)
  const [datasetsFailed, setDatasetsFailed] = useState(false)
  const [path, setPath] = useState('')
  const [useAi, setUseAi] = useState(true)
  const [running, setRunning] = useState(false)
  const [progress, setProgress] = useState(0)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [customise, setCustomise] = useState(false)
  const [profile, setProfile] = useState<AuditProfile>(DEFAULT_PROFILE)
  const classNames = datasets.find((d) => d.path === path)?.class_names ?? []

  useEffect(() => {
    listDatasets()
      .then((d) => {
        setDatasets(d)
        if (d[0]) setPath(d[0].path)
      })
      // No dataset list = static site or server down: shown as a note, not an error.
      .catch(() => setDatasetsFailed(true))
      .finally(() => setDatasetsLoaded(true))
  }, [])

  const run = async () => {
    setError('')
    setRunning(true)
    setProgress(0)
    setMessage('Starting...')
    try {
      const { job_id } = customise
        ? await api.startAuditWithProfile(path, useAi, profile)
        : await startAudit(path, useAi)
      for (;;) {
        await new Promise((r) => setTimeout(r, 1000))
        const job = await getJob(job_id)
        setProgress(job.progress)
        setMessage(job.message)
        if (job.status === 'error') throw new Error(job.message || 'Audit failed')
        if (job.status === 'done' && job.report_id) {
          await refresh()
          await openReport(job.report_id)
          nav('/overview')
          break
        }
      }
    } catch (e) {
      setError(String(e))
    } finally {
      setRunning(false)
    }
  }

  const pct = Math.round(progress <= 1 ? progress * 100 : progress)
  const selected = datasets.find((d) => d.path === path)
  const s = report?.summary
  const noLiveAudits = datasetsLoaded && (datasetsFailed || STATIC_MODE)
  const total = report?.issues.length ?? 0
  const approved = report?.issues.filter((i) => i.review_status === 'approved').length ?? 0
  const rejected = report?.issues.filter((i) => i.review_status === 'rejected').length ?? 0
  const reviewedPct = total ? Math.round(((approved + rejected) / total) * 100) : 0

  return (
    <div>
      <PageHeader
        title="Dataset quality audit"
        description={
          <>
            DataLens checks a YOLO dataset for labelling mistakes, ranks every <em>suspected</em> issue by priority, and
            lets a person approve or reject each one.
          </>
        }
        next={{ to: '/overview', label: 'Overview' }}
      />

      <WorkflowStrip report={report} reportId={activeId} />

      <div className="mb-6 flex items-start gap-2.5 px-2 text-sm text-ink-muted">
        <Info size={16} className="mt-0.5 shrink-0" />
        <span>{SAMPLE_PHOTO_NOTE}</span>
      </div>

      {/* Report currently open */}
      {booting && !report ? (
        <div className="mb-10 grid gap-5 lg:grid-cols-12">
          <Skeleton className="h-[300px] rounded-[24px] lg:col-span-5" />
          <div className="grid gap-5 sm:grid-cols-2 lg:col-span-7">
            {[0, 1, 2, 3].map((i) => (
              <Skeleton key={i} className="h-[140px] rounded-[24px]" />
            ))}
          </div>
        </div>
      ) : report && s ? (
        <section className="mb-10 grid gap-5 lg:grid-cols-12" aria-label="Report currently open">
          <Card tone="hero" className="flex flex-col p-8 lg:col-span-5">
            <div className="text-xs font-semibold tracking-[0.08em] text-hero-muted uppercase">
              Report currently open
            </div>
            <div className="mt-1 text-lg font-semibold">{report.dataset.name}</div>
            <div className="text-sm text-hero-muted">
              {report.model ? 'Rules + AI checks' : 'Rule checks only'}
              {report.created_at &&
                report.created_at !== 'MOCK' &&
                ` · ${report.created_at.replace('T', ' ').slice(0, 16)}`}
            </div>
            <div className="mt-8 text-sm text-hero-muted">Images with no issues flagged</div>
            <div className="num-display mt-2 text-[72px]">
              {s.quality_score}
              <span className="text-[40px] text-hero-muted">%</span>
            </div>
            <p className="mt-4 max-w-sm text-sm text-hero-muted">
              This is the share of images the audit did not flag, not certified accuracy.
            </p>
            <div className="mt-auto flex flex-wrap gap-2 pt-8">
              <button onClick={() => nav('/review')} className={cx(btn.lime)}>
                <ScanSearch size={16} /> Review suspected issues
              </button>
              <button
                onClick={() => nav('/overview')}
                className="inline-flex items-center gap-2 rounded-full border border-hero-muted/40 px-5 py-2.5 text-sm font-semibold text-hero-ink hover:bg-white/10"
              >
                See charts
              </button>
            </div>
          </Card>

          <div className="grid gap-5 sm:grid-cols-2 lg:col-span-7">
            <Card>
              <Stat
                label="Images checked"
                value={s.total_images}
                sub={`${report.dataset.num_annotations} labelled boxes`}
              />
            </Card>
            <Card>
              <Stat
                label="Images with suspected issues"
                value={s.flagged_images}
                dot="pending"
                sub={
                  s.total_images
                    ? `${Math.round((s.flagged_images / s.total_images) * 100)}% of images checked`
                    : undefined
                }
              />
            </Card>
            <Card>
              <Stat
                label="Total suspected issues"
                value={s.total_issues}
                sub={`Across ${Object.values(s.issues_by_type).filter((n) => n > 0).length} issue types`}
              />
            </Card>
            <Card>
              <Stat
                label="Review progress"
                value={
                  <>
                    {reviewedPct}
                    <span className="text-[30px] text-ink-muted">%</span>
                  </>
                }
              />
              <SegmentBar
                className="mt-4"
                total={total}
                label={`${approved} approved, ${rejected} rejected, ${total - approved - rejected} still pending`}
                segments={[
                  { value: approved, className: 'bg-st-approved', title: 'Approved' },
                  { value: rejected, className: 'bg-st-neutral', title: 'Rejected' },
                ]}
              />
              <div className="mt-2 text-xs text-ink-muted">
                {approved + rejected} of {total} decided · hatched = still pending
              </div>
            </Card>
          </div>
        </section>
      ) : (
        <div className="mb-10">
          <EmptyState icon={<Database size={20} />} title="No report open yet">
            Run an audit below, or open one of the saved reports further down this page.
          </EmptyState>
        </div>
      )}

      {/* Run a new audit */}
      <div id="run-audit-card" className="mb-10 grid scroll-mt-4 gap-5 lg:grid-cols-12">
        <Card className="space-y-5 lg:col-span-7">
          <CardTitle>
            <span className="flex items-center gap-2">
              <Play size={17} /> Run a new audit
            </span>
          </CardTitle>

          {noLiveAudits ? (
            <div className="rounded-[18px] bg-card-alt p-5">
              <div className="font-semibold">Live audits run on the local app. This site shows saved reports.</div>
              <p className="mt-1 text-sm text-ink-muted">
                Open any saved report below to explore the dashboard, review queue and exports.
              </p>
              <a href="#saved-reports" className={cx(btn.outline, btn.small, 'mt-4')}>
                Jump to saved reports <ArrowRight size={14} />
              </a>
            </div>
          ) : (
            <>
              <div>
                <label htmlFor="dataset" className="mb-1.5 flex items-center gap-1.5 text-sm font-semibold">
                  <Database size={15} /> 1. Dataset to audit
                </label>
                <select
                  id="dataset"
                  value={path}
                  onChange={(e) => {
                    setPath(e.target.value)
                    setProfile((p) => ({ ...p, allowed_classes: null }))
                  }}
                  disabled={running || datasets.length === 0}
                  className="w-full rounded-full border border-line bg-card px-4 py-2.5 text-sm text-ink"
                >
                  {datasets.length === 0 && <option>No datasets found (server not running?)</option>}
                  {datasets.map((d) => (
                    <option key={d.path} value={d.path}>
                      {d.name} ({d.num_images} photos)
                    </option>
                  ))}
                </select>
                {selected ? (
                  <p className="mt-1.5 px-1 text-xs text-ink-muted">
                    Folder <code>{selected.path}</code>: {selected.num_images} photos with their YOLO label files and
                    data.yaml.
                  </p>
                ) : (
                  <p className="mt-1.5 px-1 text-xs text-ink-muted">
                    Put a YOLO dataset in <code>datasets/</code> (or run <code>python scripts/fetch_sample.py</code>)
                    and reload. You can still open the saved reports below.
                  </p>
                )}
              </div>

              <label className="flex items-start gap-3 rounded-[18px] bg-card-alt p-4 text-sm">
                <input
                  type="checkbox"
                  className="mt-1"
                  checked={useAi}
                  onChange={(e) => setUseAi(e.target.checked)}
                  disabled={running}
                />
                <span>
                  <span className="font-semibold">2. Include AI checks</span>
                  <span className="block text-xs text-ink-muted">
                    Runs a pretrained detector on every photo (measured about 0.15 s per photo on a laptop CPU). Off =
                    rule checks only.
                  </span>
                </span>
              </label>

              <label className="flex items-start gap-3 rounded-[18px] bg-card-alt p-4 text-sm">
                <input
                  type="checkbox"
                  className="mt-1"
                  checked={customise}
                  onChange={(e) => setCustomise(e.target.checked)}
                  disabled={running}
                />
                <span>
                  <span className="font-semibold">Customise audit rules (profile)</span>
                  <span className="block text-xs text-ink-muted">
                    Limit classes, set the smallest allowed box, and tune the AI confidence.
                  </span>
                </span>
              </label>
              {customise && (
                <ProfileForm profile={profile} onChange={setProfile} classNames={classNames} disabled={running} />
              )}

              <button
                onClick={run}
                disabled={running || !path || datasets.length === 0}
                className={cx(btn.primary, 'w-full py-3')}
              >
                {running ? 'Auditing...' : `3. Audit ${selected?.name ?? 'dataset'}`}
              </button>

              {running && (
                <div>
                  <SegmentBar
                    total={100}
                    label={`Audit ${pct}% done`}
                    segments={[{ value: pct, className: 'bg-lime transition-all', title: 'Done' }]}
                  />
                  <div className="mt-2 text-xs text-ink-muted tabular">
                    {pct}% · {message}
                  </div>
                </div>
              )}
              {error && (
                <ErrorState
                  title="The audit did not finish"
                  hint="Check that the server is still running and the dataset folder is readable, then try again."
                  detail={error}
                />
              )}
            </>
          )}
        </Card>

        <Card tone="alt" className="space-y-5 lg:col-span-5">
          <CardTitle>
            <span className="flex items-center gap-2">
              <ListChecks size={17} /> What the audit checks
            </span>
          </CardTitle>
          <div>
            <div className="mb-2.5 flex items-center gap-1.5 text-xs font-semibold tracking-[0.06em] text-ink-muted uppercase">
              <Bot size={14} /> AI checks (pretrained detector, no training)
            </div>
            <CheckList types={AI_TYPES} enabled={useAi} />
          </div>
          <div>
            <div className="mb-2.5 text-xs font-semibold tracking-[0.06em] text-ink-muted uppercase">
              Rule checks (always on)
            </div>
            <CheckList types={RULE_TYPES} enabled />
          </div>
          <p className="border-t border-line pt-4 text-xs text-ink-muted">
            Every flag is a suspected issue for a human to confirm, never an automatic correction.
          </p>
        </Card>
      </div>

      {/* Saved reports */}
      <section id="saved-reports" className="scroll-mt-4">
        <h2 className="mb-4 text-xl font-semibold">Saved audit reports</h2>
        {booting && reports.length === 0 ? (
          <div className="grid gap-4 md:grid-cols-2">
            <Skeleton className="h-[92px] rounded-[20px]" />
            <Skeleton className="h-[92px] rounded-[20px]" />
          </div>
        ) : reports.length === 0 ? (
          <EmptyState title="No saved reports yet">Run an audit above and its report will be listed here.</EmptyState>
        ) : (
          <div className="grid gap-4 md:grid-cols-2">
            {reports.map((r) => {
              const current = r.id === activeId
              return (
                <div
                  key={r.id}
                  className={cx(
                    'flex items-center justify-between gap-4 rounded-[20px] bg-card p-5 shadow-card',
                    current && 'ring-2 ring-ink',
                  )}
                >
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2 font-semibold">
                      <span className="truncate">{r.name}</span>
                      {r.id === 'demo' && (
                        <span className="text-xs font-medium text-ink-muted">(precomputed demo: real audit)</span>
                      )}
                      {r.id === 'demo-injected' && (
                        <span className="text-xs font-medium text-ink-muted">
                          (precomputed demo: 58 planted mistakes)
                        </span>
                      )}
                      {r.is_mock && <span className="text-xs font-semibold text-ink-muted">(mock)</span>}
                    </div>
                    <div className="mt-1 text-sm text-ink-muted tabular">
                      {r.total_issues} suspected issues · {r.flagged_images}/{r.total_images} images flagged · no issues
                      flagged on {r.quality_score}%
                    </div>
                  </div>
                  <button
                    onClick={async () => {
                      await openReport(r.id)
                      nav('/review')
                    }}
                    className={cx(current ? btn.outline : btn.primary, btn.small, 'shrink-0')}
                  >
                    {current ? 'Open (current)' : 'Open'}
                  </button>
                </div>
              )
            })}
          </div>
        )}
      </section>
    </div>
  )
}
