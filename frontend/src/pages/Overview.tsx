import { Bar, BarChart, CartesianGrid, Cell, LabelList, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import type { AuditReport } from '../types'
import { issueLabel } from '../labels'
import { Card, CardTitle, EmptyState, PageHeader, Stat } from '../ui/kit'
import { useTheme } from '../ui/theme'
import { chartTokens } from '../ui/tokens'

type Row = { name: string; value: number; fill?: string }

const toRows = (
  obj: Record<string, number>,
  colors?: Record<string, string>,
  label = (k: string) => k.replace(/_/g, ' '),
): Row[] =>
  Object.entries(obj ?? {}).map(([key, value]) => ({
    name: label(key),
    value,
    fill: colors?.[key],
  }))

const ROW_H = 34

function ChartCard({ title, rows, note, color }: { title: string; rows: Row[]; note?: string; color: string }) {
  const t = chartTokens(useTheme().theme)
  // Give the category axis room for the longest name so no bar loses its label.
  const longest = rows.reduce((m, r) => Math.max(m, r.name.length), 0)
  const axisW = Math.min(220, Math.max(80, longest * 7.4 + 16))
  const height = Math.max(120, rows.length * ROW_H + 40)

  return (
    <Card>
      <CardTitle aside={note && <span className="text-xs text-ink-muted">{note}</span>}>{title}</CardTitle>
      {rows.length === 0 ? (
        <div className="rounded-[16px] bg-card-alt p-6 text-center text-sm text-ink-muted">
          Nothing to show for this report.
        </div>
      ) : (
        <div style={{ height }}>
          <ResponsiveContainer width="100%" height="100%">
            <BarChart
              data={rows}
              layout="vertical"
              margin={{ left: 0, right: 40, top: 4, bottom: 4 }}
              barCategoryGap={8}
            >
              <CartesianGrid stroke={t.line} horizontal={false} />
              <XAxis
                type="number"
                stroke={t.muted}
                tick={{ fill: t.muted, fontSize: 12 }}
                tickLine={false}
                axisLine={{ stroke: t.line }}
                allowDecimals={false}
              />
              <YAxis
                type="category"
                dataKey="name"
                width={axisW}
                interval={0}
                tick={{ fill: t.ink, fontSize: 13 }}
                tickLine={false}
                axisLine={false}
              />
              <Tooltip
                cursor={{ fill: t.cardAlt }}
                contentStyle={{
                  background: t.card,
                  border: `1px solid ${t.line}`,
                  borderRadius: 14,
                  color: t.ink,
                  boxShadow: '0 8px 24px rgba(0,0,0,0.12)',
                }}
                labelStyle={{ color: t.ink, fontWeight: 600 }}
                itemStyle={{ color: t.ink }}
                formatter={(v) => [v, 'Count']}
              />
              <Bar dataKey="value" radius={[0, 10, 10, 0]} maxBarSize={22}>
                {rows.map((r, i) => (
                  <Cell key={i} fill={r.fill ?? color} />
                ))}
                <LabelList dataKey="value" position="right" fill={t.muted} fontSize={12} />
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}
    </Card>
  )
}

export default function Overview({ report }: { report: AuditReport }) {
  const t = chartTokens(useTheme().theme)
  const s = report.summary
  const allClasses = toRows(report.dataset.class_distribution).sort((a, b) => b.value - a.value)
  const classRows = allClasses.slice(0, 15)
  const typeRows = toRows(s.issues_by_type, undefined, issueLabel).sort((a, b) => b.value - a.value)
  const order = ['high', 'medium', 'low']
  const sevRows = toRows(s.issues_by_severity, t.sev, (k) => k[0].toUpperCase() + k.slice(1)).sort(
    (a, b) => order.indexOf(a.name.toLowerCase()) - order.indexOf(b.name.toLowerCase()),
  )

  return (
    <div>
      <PageHeader
        title="Overview"
        description="What kinds of suspected issues the audit found, how serious they are, and how the labels are spread across classes."
        next={{ to: '/review', label: 'Review' }}
      />

      <div className="mb-6 grid gap-5 sm:grid-cols-2 xl:grid-cols-4">
        <Card>
          <Stat size="md" label="Images checked" value={s.total_images} />
        </Card>
        <Card>
          <Stat size="md" label="Images with suspected issues" value={s.flagged_images} dot="pending" />
        </Card>
        <Card>
          <Stat size="md" label="Suspected issues" value={s.total_issues} />
        </Card>
        <Card>
          <Stat
            size="md"
            label="Images with no issues flagged"
            dot="teal"
            value={
              <>
                {s.quality_score}
                <span className="text-[22px] text-ink-muted">%</span>
              </>
            }
          />
        </Card>
      </div>

      {s.total_issues === 0 && (
        <div className="mb-6">
          <EmptyState title="No issues flagged in this report">
            The charts below still show how labels are spread across classes.
          </EmptyState>
        </div>
      )}

      <div className="grid gap-5 lg:grid-cols-12">
        <div className="lg:col-span-7">
          <ChartCard title="Suspected issues by type" rows={typeRows} color={t.blue} />
        </div>
        <div className="lg:col-span-5">
          <ChartCard title="Suspected issues by severity" rows={sevRows} color={t.neutral} />
        </div>
        <div className="lg:col-span-12">
          <ChartCard
            title="Labels per class"
            note={allClasses.length > 15 ? `Top 15 of ${allClasses.length} classes` : undefined}
            rows={classRows}
            color={t.blue}
          />
        </div>
      </div>
    </div>
  )
}
