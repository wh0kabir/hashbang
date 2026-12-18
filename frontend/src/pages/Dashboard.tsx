import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Bot, CheckCircle2, Database, Info, ListChecks, Play, ScanSearch } from 'lucide-react'
import { getJob, listDatasets, startAudit } from '../api'
import { ISSUE_INFO, SAMPLE_PHOTO_NOTE } from '../labels'
import { api } from '../roundTwoApi'
import ProfileForm, { DEFAULT_PROFILE } from '../components/ProfileForm'
import type { AuditProfile } from '../roundTwoTypes'
import type { AuditReport, DatasetListItem, IssueType, ReportListItem } from '../types'

interface Props {
  reports: ReportListItem[]
  activeId: string | null
  report: AuditReport | null
  openReport: (id: string) => Promise<void>
  refresh: () => Promise<unknown>
}

const RULE_TYPES = Object.keys(ISSUE_INFO).filter((t) => ISSUE_INFO[t as IssueType].source === 'Rules') as IssueType[]
const AI_TYPES = Object.keys(ISSUE_INFO).filter((t) => ISSUE_INFO[t as IssueType].source === 'AI') as IssueType[]

function CheckList({ types, enabled }: { types: IssueType[]; enabled: boolean }) {
  return (
    <ul className="space-y-2">
      {types.map((t) => (
        <li key={t} className={`flex gap-2 text-sm ${enabled ? '' : 'opacity-40'}`}>
          <CheckCircle2 size={16} className="mt-0.5 shrink-0 text-indigo-400" />
          <span>
            <span className="font-medium text-zinc-100">{ISSUE_INFO[t].label}</span>
            <span className="text-zinc-400"> - {ISSUE_INFO[t].what}</span>
          </span>
        </li>
      ))}
    </ul>
  )
}

export default function Dashboard({ reports, activeId, report, openReport, refresh }: Props) {
  const nav = useNavigate()
  const [datasets, setDatasets] = useState<DatasetListItem[]>([])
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
      .catch((e) => setError(String(e)))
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

  return (
    <div className="max-w-5xl space-y-6">
      <div>
        <h1 className="text-2xl font-semibold">Dataset quality audit</h1>
        <p className="mt-1 text-sm text-zinc-400">
          DataLens checks a YOLO object-detection dataset for labelling mistakes, ranks every{' '}
          <em>suspected</em> problem by priority, and lets a person approve or reject each one.
        </p>
      </div>

      <div className="flex gap-2 rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-sm text-amber-200">
        <Info size={16} className="mt-0.5 shrink-0" />
        <span>{SAMPLE_PHOTO_NOTE}</span>
      </div>

      {/* Current report */}
      {report && s && (
        <div className="rounded-lg border border-zinc-800 bg-zinc-900/50 p-4">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <div>
              <div className="text-xs uppercase tracking-wide text-zinc-500">Report currently open</div>
              <div className="text-lg font-semibold">
                {report.dataset.name}{' '}
                <span className="text-sm font-normal text-zinc-400">
                  · {report.model ? 'rules + AI checks' : 'rule checks only'}
                  {report.created_at && report.created_at !== 'MOCK' && ` · ${report.created_at.replace('T', ' ').slice(0, 16)}`}
                </span>
              </div>
            </div>
            <div className="flex gap-2">
              <button onClick={() => nav('/review')} className="flex items-center gap-1 rounded-md bg-indigo-600 px-3 py-2 text-sm font-medium hover:bg-indigo-500">
                <ScanSearch size={16} /> Review issues
              </button>
              <button onClick={() => nav('/overview')} className="rounded-md border border-zinc-700 px-3 py-2 text-sm hover:bg-zinc-800">
                See charts
              </button>
            </div>
          </div>
          <div className="grid gap-3 sm:grid-cols-4">
            {[
              ['Quality score', `${s.quality_score}%`],
              ['Photos checked', s.total_images],
              ['Photos with a suspected issue', s.flagged_images],
              ['Suspected issues', s.total_issues],
            ].map(([k, v]) => (
              <div key={k} className="rounded-md bg-zinc-950/60 p-3">
                <div className="text-xs text-zinc-400">{k}</div>
                <div className="text-2xl font-semibold">{v}</div>
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-[1fr_1.3fr]">
        {/* Run a new audit */}
        <div className="space-y-4 rounded-lg border border-zinc-800 bg-zinc-900/50 p-4">
          <h2 className="flex items-center gap-2 font-medium">
            <Play size={16} className="text-indigo-400" /> Run a new audit
          </h2>

          <div>
            <label className="mb-1 flex items-center gap-1 text-sm text-zinc-400">
              <Database size={14} /> 1. Dataset to audit
            </label>
            <select
              value={path}
              onChange={(e) => {
                setPath(e.target.value)
                setProfile((p) => ({ ...p, allowed_classes: null }))
              }}
              disabled={running || datasets.length === 0}
              className="w-full rounded-md border border-zinc-700 bg-zinc-900 p-2 text-sm"
            >
              {datasets.length === 0 && <option>No datasets found (server not running?)</option>}
              {datasets.map((d) => (
                <option key={d.path} value={d.path}>
                  {d.name} ({d.num_images} photos)
                </option>
              ))}
            </select>
            {selected ? (
              <p className="mt-1 text-xs text-zinc-500">
                Folder <code>{selected.path}</code>: {selected.num_images} photos with their YOLO label files and data.yaml.
              </p>
            ) : (
              <p className="mt-1 text-xs text-zinc-500">
                Put a YOLO dataset in <code>datasets/</code> (or run <code>python scripts/fetch_sample.py</code>) and reload.
                You can still open the saved reports below.
              </p>
            )}
          </div>

          <label className="flex items-start gap-2 text-sm">
            <input type="checkbox" className="mt-1" checked={useAi} onChange={(e) => setUseAi(e.target.checked)} disabled={running} />
            <span>
              2. Include AI checks
              <span className="block text-xs text-zinc-500">
                Runs a pretrained detector on every photo (measured about 0.15 s per photo on a laptop CPU). Off = rule checks only.
              </span>
            </span>
          </label>

          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={customise}
              onChange={(e) => setCustomise(e.target.checked)}
              disabled={running}
            />
            Customise audit rules (profile)
          </label>
          {customise && (
            <ProfileForm profile={profile} onChange={setProfile} classNames={classNames} disabled={running} />
          )}

          <button
            onClick={run}
            disabled={running || !path || datasets.length === 0}
            className="w-full rounded-md bg-indigo-600 px-4 py-2 text-sm font-medium hover:bg-indigo-500 disabled:opacity-50"
          >
            {running ? 'Auditing...' : `3. Audit ${selected?.name ?? 'dataset'}`}
          </button>

          {running && (
            <div>
              <div className="h-2 overflow-hidden rounded bg-zinc-800">
                <div className="h-full bg-indigo-500 transition-all" style={{ width: `${pct}%` }} />
              </div>
              <div className="mt-1 text-xs text-zinc-400">{pct}% · {message}</div>
            </div>
          )}
          {error && <div className="text-sm text-red-400">{error}</div>}
        </div>

        {/* What gets checked */}
        <div className="space-y-4 rounded-lg border border-zinc-800 bg-zinc-900/50 p-4">
          <h2 className="flex items-center gap-2 font-medium">
            <ListChecks size={16} className="text-indigo-400" /> What the audit checks
          </h2>
          <div>
            <div className="mb-2 flex items-center gap-1 text-xs uppercase tracking-wide text-zinc-500">
              <Bot size={14} /> AI checks (pretrained detector, no training)
            </div>
            <CheckList types={AI_TYPES} enabled={useAi} />
          </div>
          <div>
            <div className="mb-2 text-xs uppercase tracking-wide text-zinc-500">Rule checks (always on)</div>
            <CheckList types={RULE_TYPES} enabled />
          </div>
          <p className="text-xs text-zinc-500">
            Every flag is a suspected issue for a human to confirm, never an automatic correction.
          </p>
        </div>
      </div>

      <div>
        <h2 className="mb-2 text-sm font-medium text-zinc-300">Saved audit reports</h2>
        <div className="space-y-2">
          {reports.length === 0 && <div className="text-sm text-zinc-500">No reports yet.</div>}
          {reports.map((r) => (
            <div key={r.id} className="flex items-center justify-between rounded-lg border border-zinc-800 bg-zinc-900/50 p-3 text-sm">
              <div>
                <div className="font-medium">
                  {r.name}
                  {r.id === 'demo' && <span className="ml-2 text-xs text-indigo-300">(precomputed demo: real audit)</span>}
                  {r.id === 'demo-injected' && <span className="ml-2 text-xs text-indigo-300">(precomputed demo: 58 planted mistakes)</span>}
                  {r.is_mock && <span className="ml-2 text-xs text-amber-400">(mock)</span>}
                </div>
                <div className="text-xs text-zinc-400">
                  {r.total_issues} suspected issues · {r.flagged_images}/{r.total_images} photos flagged · quality {r.quality_score}%
                </div>
              </div>
              <button
                onClick={async () => {
                  await openReport(r.id)
                  nav('/review')
                }}
                className={`rounded-md px-3 py-1 ${r.id === activeId ? 'bg-zinc-800 text-zinc-300' : 'border border-zinc-700 hover:bg-zinc-800'}`}
              >
                {r.id === activeId ? 'Open (current)' : 'Open'}
              </button>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
