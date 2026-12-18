import { useEffect, useState } from 'react'
import { RefreshCw } from 'lucide-react'
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { STATIC_NOTE, getJob } from '../api'
import { issueLabel } from '../labels'
import { api } from '../roundTwoApi'
import type { CompareResponse, Verification } from '../roundTwoTypes'
import { Card, ErrorState, MockNote, SegmentBar, Stat, btn, cx } from '../ui/kit'
import { markStep } from '../ui/progress'
import { useTheme } from '../ui/theme'
import { chartTokens } from '../ui/tokens'

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms))

export default function BeforeAfter({ reportId }: { reportId: string }) {
  const [cmp, setCmp] = useState<CompareResponse | null>(null)
  const [ver, setVer] = useState<Verification | null>(null)
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState<string | null>(null)
  const t = chartTokens(useTheme().theme)

  // Load an earlier re-audit if one exists (a 404 here is normal, so ignore errors).
  useEffect(() => {
    if (api.isMock) return
    Promise.all([api.compareIfAny(reportId), api.verification(reportId)])
      .then(([c, v]) => {
        if (!c) return
        setCmp(c)
        setVer(v)
        markStep(reportId, 'reaudited')
      })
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
      if (!api.isMock) markStep(reportId, 'reaudited')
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
    ? types.map((ty) => ({
        type: issueLabel(ty),
        Before: cmp.before.issues_by_type[ty] ?? 0,
        After: cmp.after.issues_by_type[ty] ?? 0,
      }))
    : []
  const axisW = Math.min(200, Math.max(90, rows.reduce((m, r) => Math.max(m, r.type.length), 0) * 7.4 + 16))
  const changeTotal = cmp
    ? cmp.issue_changes.resolved + cmp.issue_changes.remaining + cmp.issue_changes.newly_introduced
    : 0

  return (
    <section>
      <div className="mb-4 flex flex-wrap items-end justify-between gap-4">
        <div>
          <h2 className="text-xl font-semibold">Re-audit</h2>
          <p className="mt-1 text-ink-muted">
            Audits the corrected labels again with the same rules. Apply some fixes on Review first.
          </p>
        </div>
        <div className="flex items-center gap-3">
          {busy && <span className="text-sm text-ink-muted">{msg}</span>}
          {api.isStatic() && <span className="text-sm text-ink-muted">{STATIC_NOTE}</span>}
          <button onClick={run} disabled={busy || api.isStatic()} className={btn.primary}>
            <RefreshCw size={16} className={cx(busy && 'animate-spin')} />
            {busy ? 'Re-auditing…' : 'Re-audit corrected dataset'}
          </button>
        </div>
      </div>
      {api.isMock && (
        <div className="mb-4">
          <MockNote />
        </div>
      )}
      {err && (
        <div className="mb-4">
          <ErrorState
            title="The re-audit did not finish"
            hint="Apply at least one fix on Review, check that the server is running, then try again."
            detail={err}
          />
        </div>
      )}

      {!cmp && !busy && !err && (
        <div className="hatch rounded-[24px] border border-dashed border-line p-8 text-center text-ink-muted">
          No re-audit yet. Once you run one, the before and after numbers appear here.
        </div>
      )}
      {!cmp && busy && (
        <div className="grid gap-5 sm:grid-cols-3" aria-busy="true">
          {[0, 1, 2].map((i) => (
            <div key={i} className="skeleton h-[140px] rounded-[24px]" />
          ))}
        </div>
      )}

      {cmp && (
        <div className="space-y-5">
          <div className="grid gap-5 sm:grid-cols-3">
            <Card>
              <Stat label="Issues resolved" dot="corrected" value={cmp.issue_changes.resolved} />
            </Card>
            <Card>
              <Stat label="Remaining" dot="pending" value={cmp.issue_changes.remaining} />
            </Card>
            <Card>
              <Stat label="Newly introduced" dot="quarantined" value={cmp.issue_changes.newly_introduced} />
            </Card>
          </div>
          <SegmentBar
            total={changeTotal}
            label={`${cmp.issue_changes.resolved} resolved, ${cmp.issue_changes.remaining} remaining, ${cmp.issue_changes.newly_introduced} newly introduced`}
            segments={[
              { value: cmp.issue_changes.resolved, className: 'bg-st-corrected', title: 'Resolved' },
              { value: cmp.issue_changes.newly_introduced, className: 'bg-st-quarantined', title: 'Newly introduced' },
            ]}
          />
          <div className="grid gap-5 sm:grid-cols-2">
            <Card tone="alt">
              <Stat
                size="md"
                label="Images with no issues flagged: before"
                value={
                  <>
                    {cmp.before.quality_score}
                    <span className="text-[22px] text-ink-muted">%</span>
                  </>
                }
              />
            </Card>
            <Card tone="hero">
              <div className="text-sm text-hero-muted">Images with no issues flagged: after</div>
              <div className="num-display mt-3 text-[36px]">
                {cmp.after.quality_score}
                <span className="text-[22px] text-hero-muted">%</span>
              </div>
            </Card>
          </div>
          <Card>
            <div className="mb-3 text-base font-semibold">Suspected issues by type, before and after</div>
            <div style={{ height: Math.max(160, rows.length * 52 + 60) }}>
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={rows} layout="vertical" margin={{ left: 0, right: 24 }} barGap={3}>
                  <CartesianGrid stroke={t.line} horizontal={false} />
                  <XAxis
                    type="number"
                    tick={{ fill: t.muted, fontSize: 12 }}
                    axisLine={{ stroke: t.line }}
                    tickLine={false}
                    allowDecimals={false}
                  />
                  <YAxis
                    type="category"
                    dataKey="type"
                    width={axisW}
                    interval={0}
                    tick={{ fill: t.ink, fontSize: 13 }}
                    axisLine={false}
                    tickLine={false}
                  />
                  <Tooltip
                    cursor={{ fill: t.cardAlt }}
                    contentStyle={{ background: t.card, border: `1px solid ${t.line}`, borderRadius: 14, color: t.ink }}
                    labelStyle={{ color: t.ink, fontWeight: 600 }}
                    itemStyle={{ color: t.ink }}
                  />
                  <Legend wrapperStyle={{ color: t.muted, fontSize: 12 }} />
                  <Bar dataKey="Before" fill={t.neutral} radius={[0, 8, 8, 0]} maxBarSize={16} isAnimationActive={false} />
                  <Bar dataKey="After" fill={t.blue} radius={[0, 8, 8, 0]} maxBarSize={16} isAnimationActive={false} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </Card>
          <div className="text-sm text-ink-muted">{cmp.note}</div>

          {ver && (
            <Card>
              <div className="text-base font-semibold">Independent check</div>
              {ver.available ? (
                <>
                  <div className="mt-1 text-sm text-ink-muted">{ver.method}</div>
                  <div className="mt-5 grid gap-5 sm:grid-cols-4">
                    <Stat size="md" label="Planted errors" value={ver.planted_errors} />
                    <Stat size="md" label="Fixed correctly" dot="corrected" value={ver.fixed_correctly} />
                    <Stat size="md" label="Still wrong" dot="pending" value={ver.still_wrong} />
                    <Stat size="md" label="Wrongly changed" dot="quarantined" value={ver.wrongly_changed} />
                  </div>
                </>
              ) : (
                <div className="mt-1 text-ink-muted">{ver.reason}</div>
              )}
            </Card>
          )}
        </div>
      )}
    </section>
  )
}
