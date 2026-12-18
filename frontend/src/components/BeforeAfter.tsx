import { useEffect, useState } from 'react'
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { getJob } from '../api'
import { api } from '../roundTwoApi'
import type { CompareResponse, Verification } from '../roundTwoTypes'

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms))

export default function BeforeAfter({ reportId }: { reportId: string }) {
  const [cmp, setCmp] = useState<CompareResponse | null>(null)
  const [ver, setVer] = useState<Verification | null>(null)
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState<string | null>(null)

  // Load an earlier re-audit if one exists (a 404 here is normal, so ignore errors).
  useEffect(() => {
    if (api.isMock) return
    Promise.all([api.compare(reportId), api.verification(reportId)])
      .then(([c, v]) => { setCmp(c); setVer(v) })
      .catch(() => {})
  }, [reportId])

  const run = async () => {
    setBusy(true)
    setErr(null)
    setMsg('Starting…')
    try {
      if (!api.isMock) {
        const { job_id } = await api.reaudit(reportId)
        for (;;) {
          await sleep(1000)
          const job = await getJob(job_id)
          setMsg(job.message)
          if (job.status === 'error') throw new Error(job.message || 'Re-audit failed')
          if (job.status === 'done') break
        }
      }
      const [c, v] = await Promise.all([api.compare(reportId), api.verification(reportId)])
      setCmp(c)
      setVer(v)
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Re-audit failed')
    } finally {
      setBusy(false)
    }
  }

  const types = cmp
    ? [...new Set([...Object.keys(cmp.before.issues_by_type), ...Object.keys(cmp.after.issues_by_type)])]
    : []
  const rows = cmp
    ? types.map((t) => ({
        type: t.replace(/_/g, ' '),
        Before: cmp.before.issues_by_type[t] ?? 0,
        After: cmp.after.issues_by_type[t] ?? 0,
      }))
    : []

  const Stat = ({ label, value, cls }: { label: string; value: number | string; cls?: string }) => (
    <div className="rounded-lg border border-zinc-800 bg-zinc-900/50 p-3">
      <div className="text-xs text-zinc-400">{label}</div>
      <div className={`mt-1 text-2xl font-semibold ${cls ?? ''}`}>{value}</div>
    </div>
  )

  return (
    <div className="space-y-4 border-t border-zinc-800 pt-6">
      <div className="flex items-center gap-3">
        <h2 className="text-lg font-semibold">Re-audit</h2>
        <button
          onClick={run}
          disabled={busy}
          className="rounded-md border border-zinc-600 px-3 py-1.5 text-sm hover:bg-zinc-800 disabled:opacity-50"
        >
          {busy ? 'Re-auditing…' : 'Re-audit corrected dataset'}
        </button>
        {busy && <span className="text-xs text-zinc-400">{msg}</span>}
      </div>
      <div className="text-xs text-zinc-500">
        Audits the corrected labels again with the same rules. Apply some fixes on Review first.
      </div>
      {api.isMock && (
        <div className="text-xs text-amber-400">MOCK DATA: placeholder numbers, do not screenshot for slides.</div>
      )}
      {err && <div className="text-sm text-red-400">{err}</div>}

      {cmp && (
        <>
          <div className="grid gap-3 sm:grid-cols-3">
            <Stat label="Issues resolved" value={cmp.issue_changes.resolved} cls="text-green-400" />
            <Stat label="Remaining" value={cmp.issue_changes.remaining} />
            <Stat label="Newly introduced" value={cmp.issue_changes.newly_introduced} cls="text-amber-400" />
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <Stat label="Images with no issues flagged: before" value={`${cmp.before.quality_score}%`} />
            <Stat label="Images with no issues flagged: after" value={`${cmp.after.quality_score}%`} />
          </div>
          <div className="h-64 rounded-lg border border-zinc-800 bg-zinc-900/50 p-3">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={rows}>
                <CartesianGrid stroke="#27272a" />
                <XAxis dataKey="type" stroke="#a1a1aa" fontSize={11} />
                <YAxis stroke="#a1a1aa" fontSize={11} allowDecimals={false} />
                <Tooltip contentStyle={{ background: '#18181b', border: '1px solid #3f3f46' }} />
                <Legend />
                <Bar dataKey="Before" fill="#f59e0b" />
                <Bar dataKey="After" fill="#6366f1" />
              </BarChart>
            </ResponsiveContainer>
          </div>
          <div className="text-xs text-zinc-500">{cmp.note}</div>

          {ver && (
            <div className="rounded-lg border border-zinc-800 bg-zinc-900/50 p-4 text-sm">
              <div className="mb-1 font-medium">Independent check</div>
              {ver.available ? (
                <>
                  <div className="text-xs text-zinc-400">{ver.method}</div>
                  <div className="mt-2 grid gap-2 sm:grid-cols-4">
                    <Stat label="Planted errors" value={ver.planted_errors} />
                    <Stat label="Fixed correctly" value={ver.fixed_correctly} cls="text-green-400" />
                    <Stat label="Still wrong" value={ver.still_wrong} />
                    <Stat label="Wrongly changed" value={ver.wrongly_changed} cls="text-red-400" />
                  </div>
                </>
              ) : (
                <div className="text-zinc-400">{ver.reason}</div>
              )}
            </div>
          )}
        </>
      )}
    </div>
  )
}
