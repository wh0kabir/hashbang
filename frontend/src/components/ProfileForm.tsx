import type { AuditProfile } from '../roundTwoTypes'

export const DEFAULT_PROFILE: AuditProfile = {
  name: 'Custom profile',
  allowed_classes: null,
  min_box_pixels: 4,
  empty_label_policy: 'flag',
  ai_confidence: 0.7,
}

interface Props {
  profile: AuditProfile
  onChange: (p: AuditProfile) => void
  classNames: string[]
  disabled?: boolean
}

export default function ProfileForm({ profile, onChange, classNames, disabled }: Props) {
  const set = (patch: Partial<AuditProfile>) => onChange({ ...profile, ...patch })
  const selected = profile.allowed_classes

  const toggleClass = (c: string) => {
    const cur = selected ?? []
    const next = cur.includes(c) ? cur.filter((x) => x !== c) : [...cur, c]
    set({ allowed_classes: next.length ? next : null }) // none ticked = all classes
  }

  const input = 'w-full rounded-full border border-line bg-card px-4 py-2 text-sm text-ink'

  return (
    <div className="space-y-5 rounded-[18px] border border-line p-5">
      <div>
        <label className="mb-1 block text-xs font-semibold text-ink-muted">Profile name</label>
        <input
          className={input}
          value={profile.name}
          disabled={disabled}
          onChange={(e) => set({ name: e.target.value })}
        />
      </div>

      <div>
        <div className="mb-1 flex items-center justify-between text-xs font-semibold text-ink-muted">
          <span>Allowed classes ({selected ? selected.length : 'all'})</span>
          {selected && (
            <button
              type="button"
              className="font-semibold text-ink underline-offset-2 hover:underline"
              onClick={() => set({ allowed_classes: null })}
              disabled={disabled}
            >
              Clear (use all)
            </button>
          )}
        </div>
        {classNames.length === 0 ? (
          <div className="text-xs text-ink-muted">Class list not available. All classes will be used.</div>
        ) : (
          <div className="grid max-h-44 grid-cols-2 gap-1.5 overflow-auto rounded-[14px] bg-card-alt p-3 text-sm sm:grid-cols-3">
            {classNames.map((c) => (
              <label key={c} className="flex items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={selected?.includes(c) ?? false}
                  disabled={disabled}
                  onChange={() => toggleClass(c)}
                />
                <span className="truncate">{c}</span>
              </label>
            ))}
          </div>
        )}
      </div>

      <div className="grid gap-4 sm:grid-cols-3">
        <div>
          <label className="mb-1 block text-xs font-semibold text-ink-muted">Min box size (px, 1-200)</label>
          <input
            type="number"
            min={1}
            max={200}
            className={input}
            value={profile.min_box_pixels}
            disabled={disabled}
            onChange={(e) =>
              set({ min_box_pixels: Math.min(200, Math.max(1, Math.round(Number(e.target.value) || 1))) })
            }
          />
        </div>
        <div>
          <label className="mb-1 block text-xs font-semibold text-ink-muted">Images with no labels</label>
          <select
            className={input}
            value={profile.empty_label_policy}
            disabled={disabled}
            onChange={(e) => set({ empty_label_policy: e.target.value as 'flag' | 'allow' })}
          >
            <option value="flag">Flag them</option>
            <option value="allow">Allow (valid negatives)</option>
          </select>
        </div>
        <div>
          <label className="mb-1 block text-xs font-semibold text-ink-muted">
            AI confidence: {profile.ai_confidence.toFixed(2)}
          </label>
          <input
            type="range"
            min={0.3}
            max={0.95}
            step={0.05}
            className="w-full"
            value={profile.ai_confidence}
            disabled={disabled}
            onChange={(e) => set({ ai_confidence: Number(e.target.value) })}
          />
        </div>
      </div>
    </div>
  )
}
