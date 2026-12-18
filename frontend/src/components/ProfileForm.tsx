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

  const input = 'w-full rounded-md border border-zinc-700 bg-zinc-900 p-2 text-sm'

  return (
    <div className="space-y-4 rounded-md border border-zinc-800 p-3">
      <div>
        <label className="mb-1 block text-xs text-zinc-400">Profile name</label>
        <input
          className={input}
          value={profile.name}
          disabled={disabled}
          onChange={(e) => set({ name: e.target.value })}
        />
      </div>

      <div>
        <div className="mb-1 flex items-center justify-between text-xs text-zinc-400">
          <span>Allowed classes ({selected ? selected.length : 'all'})</span>
          {selected && (
            <button
              type="button"
              className="text-indigo-400 hover:underline"
              onClick={() => set({ allowed_classes: null })}
              disabled={disabled}
            >
              Clear (use all)
            </button>
          )}
        </div>
        {classNames.length === 0 ? (
          <div className="text-xs text-zinc-500">Class list not available. All classes will be used.</div>
        ) : (
          <div className="grid max-h-40 grid-cols-2 gap-1 overflow-auto rounded-md border border-zinc-800 p-2 text-sm sm:grid-cols-3">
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
          <label className="mb-1 block text-xs text-zinc-400">Min box size (px, 1-200)</label>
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
          <label className="mb-1 block text-xs text-zinc-400">Images with no labels</label>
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
          <label className="mb-1 block text-xs text-zinc-400">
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
