import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { getJob, listDatasets, startAudit } from '../api'
import { api } from '../roundTwoApi'
import ProfileForm, { DEFAULT_PROFILE } from '../components/ProfileForm'
import type { AuditProfile } from '../roundTwoTypes'
import type { DatasetListItem, ReportListItem } from '../types'

interface Props {
  reports: ReportListItem[]
  activeId: string | null
  openReport: (id: string) => Promise<void>
  refresh: () => Promise<unknown>
}

export default function Dashboard({ reports, activeId, openReport, refresh }: Props) {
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

  return (
    <div className="max-w-3xl space-y-6">
      <h1 className="text-xl font-semibold">Dashboard</h1>

      <div className="space-y-4 rounded-lg border border-zinc-800 bg-zinc-900/50 p-4">
        <div>
          <label className="mb-1 block text-sm text-zinc-400">Dataset</label>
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
        </div>

        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={useAi}
            onChange={(e) => setUseAi(e.target.checked)}
            disabled={running}
          />
          Include AI checks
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
          className="rounded-md bg-indigo-600 px-4 py-2 text-sm font-medium hover:bg-indigo-500 disabled:opacity-50"
        >
          {running ? 'Running...' : 'Run audit'}
        </button>

        {running && (
          <div>
            <div className="h-2 overflow-hidden rounded bg-zinc-800">
              <div className="h-full bg-indigo-500 transition-all" style={{ width: `${pct}%` }} />
            </div>
            <div className="mt-1 text-xs text-zinc-400">
              {pct}% {message}
            </div>
          </div>
        )}
        {error && <div className="text-sm text-red-400">{error}</div>}
      </div>

      <div>
        <h2 className="mb-2 text-sm font-medium text-zinc-300">Previous reports</h2>
        <div className="space-y-2">
          {reports.length === 0 && <div className="text-sm text-zinc-500">No reports yet.</div>}
          {reports.map((r) => (
            <div
              key={r.id}
              className="flex items-center justify-between rounded-lg border border-zinc-800 bg-zinc-900/50 p-3 text-sm"
            >
              <div>
                <div className="font-medium">
                  {r.name} {r.is_mock && <span className="text-xs text-amber-400">(mock)</span>}
                </div>
                <div className="text-xs text-zinc-400">
                  {r.total_issues} issues · {r.flagged_images}/{r.total_images} photos flagged ·
                  quality {r.quality_score}%
                </div>
              </div>
              <button
                onClick={async () => {
                  await openReport(r.id)
                  nav('/overview')
                }}
                className="rounded-md border border-zinc-700 px-3 py-1 hover:bg-zinc-800"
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