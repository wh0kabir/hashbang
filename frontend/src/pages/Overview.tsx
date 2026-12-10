import {
  Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'
import type { AuditReport } from '../types'
import { issueLabel } from '../labels'

type Row = { name: string; value: number; fill?: string }

const sevColor: Record<string, string> = {
  high: '#ef4444',
  medium: '#f59e0b',
  low: '#60a5fa',
}

const tooltipStyle = {
  backgroundColor: '#18181b',
  border: '1px solid #3f3f46',
  borderRadius: 6,
  color: '#fafafa',
}

const toRows = (obj: Record<string, number>, colors?: Record<string, string>, label = (k: string) => k.replace(/_/g, ' ')): Row[] =>
  Object.entries(obj ?? {}).map(([key, value]) => ({
    name: label(key),
    value,
    fill: colors?.[key],
  }))

function StatCard({ label, value }: { label: string; value: string | number }) {
  return (
    <div className="rounded-lg border border-zinc-800 bg-zinc-900/50 p-4">
      <div className="text-sm text-zinc-400">{label}</div>
      <div className="mt-1 text-3xl font-semibold">{value}</div>
    </div>
  )
}

function ChartCard({ title, rows }: { title: string; rows: Row[] }) {
  return (
    <div className="rounded-lg border border-zinc-800 bg-zinc-900/50 p-4">
      <h3 className="mb-3 text-sm font-medium text-zinc-300">{title}</h3>
      <div className="h-64">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={rows} layout="vertical" margin={{ left: 8, right: 16 }}>
            <CartesianGrid stroke="#27272a" horizontal={false} />
            <XAxis type="number" stroke="#71717a" fontSize={12} allowDecimals={false} />
            <YAxis type="category" dataKey="name" stroke="#71717a" fontSize={12} width={130} />
            <Tooltip contentStyle={tooltipStyle} cursor={{ fill: '#27272a' }} />
            <Bar dataKey="value" radius={[0, 4, 4, 0]}>
              {rows.map((r, i) => (
                <Cell key={i} fill={r.fill ?? '#6366f1'} />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
    </div>
  )
}

export default function Overview({ report }: { report: AuditReport }) {
  const s = report.summary
  const classRows = toRows(report.dataset.class_distribution)
    .sort((a, b) => b.value - a.value)
    .slice(0, 15)
  return (
    <div className="space-y-6">
      <h1 className="text-xl font-semibold">Overview</h1>

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard label="Photos" value={s.total_images} />
        <StatCard label="Photos with a suspected issue" value={s.flagged_images} />
        <StatCard label="Suspected issues" value={s.total_issues} />
        <StatCard label="Quality score" value={`${s.quality_score}%`} />
      </div>

      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        <ChartCard title="Suspected issues by type" rows={toRows(s.issues_by_type, undefined, issueLabel)} />
        <ChartCard title="Issues by severity" rows={toRows(s.issues_by_severity, sevColor)} />
        <ChartCard title="Labels per class (top 15)" rows={classRows} />
      </div>
    </div>
  )
}