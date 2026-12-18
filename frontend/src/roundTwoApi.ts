import type {
  Acceptance, ApplyResult, ChangeItem, CompareResponse, ExportMode, ExportResult, FixPreview,
  GalleryResponse, UndoResult, AuditProfile, Verification,
} from './roundTwoTypes'
import { STATIC_NOTE, isStatic, whenServerChecked } from './api'

const USE_MOCK = false // Round 2 endpoints are live (server/round2.py)
const BASE = '/api'

async function http<T>(path: string, init?: RequestInit): Promise<T> {
  if (!(await whenServerChecked())) return staticHttp<T>(path, init)
  const r = await fetch(BASE + path, init)
  if (!r.ok) {
    let msg = `Request failed (${r.status})`
    try { msg = (await r.json()).detail?.message ?? msg } catch { /* keep default */ }
    throw new Error(msg)
  }
  return r.json()
}
// Static host (no Python server): GETs read the snapshot in /static-api/ (scripts/export_static.py),
// every write is refused with STATIC_NOTE. The gallery filters run here, the same way as the server.
async function staticHttp<T>(path: string, init?: RequestInit): Promise<T> {
  const [p, query = ''] = path.split('?')
  if ((init?.method ?? 'GET') !== 'GET' || p.endsWith('/compare')) throw new Error(STATIC_NOTE)
  const fix = p.match(/^\/reports\/([^/]+)\/issues\/([^/]+)\/fix$/)
  const file = fix ? `/reports/${fix[1]}/fix/${fix[2]}.json` : p === '/profile/default' ? '/profile-default.json' : `${p}.json`
  const r = await fetch('/static-api' + file)
  if (!r.ok) throw new Error(`Not in the saved copy on this site. ${STATIC_NOTE}`)
  const data = await r.json()
  if (!p.endsWith('/gallery')) return data as T
  const g = data as GalleryResponse, q = new URLSearchParams(query)
  const status = (q.get('status') ?? '').split(',').filter(Boolean), type = q.get('type'), text = (q.get('q') ?? '').toLowerCase()
  const items = g.items
    .filter((i) => (!status.length || status.includes(i.status)) && (!type || i.issue_types.includes(type)) && i.path.toLowerCase().includes(text))
    .sort((a, b) => (q.get('sort') === 'name' ? 0 : b.top_priority - a.top_priority) || a.image_id.localeCompare(b.image_id))
  const limit = Number(q.get('limit') ?? 60), offset = Number(q.get('offset') ?? 0)
  return { ...g, total: items.length, limit, offset, items: items.slice(offset, offset + limit).map((i) => ({ ...i, thumb_url: '' })) } as T // '' = use imageUrl()
}

const post = (body?: unknown): RequestInit => ({
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: body === undefined ? undefined : JSON.stringify(body),
})

// ---- mock data (shapes only, numbers are made up) ----
const box = { x1: 0.1, y1: 0.5, x2: 0.4, y2: 0.9 }
const mockExport: ExportResult = {
  export_id: 'EXP-0001', filename: 'mock_corrected.zip', size_bytes: 1000,
  created_at: new Date().toISOString(), mode: 'corrected',
  counts: { images_in_zip: 0, labels_changed: 0, quarantined_images: 0, unresolved_issues: 0, images_excluded: 0 },
  download_url: '#',
}
const mockPreview: FixPreview = {
  issue_id: 'ISS-0004', fixable: true, action: 'move_box', fix_status: 'none',
  original: { class_name: 'bowl', line_no: 1, bbox: box },
  suggested: { class_name: 'bowl', bbox: { ...box, x2: 0.41 } },
  reason_if_not_fixable: null,
}
const mockGallery: GalleryResponse = {
  total: 1, limit: 60, offset: 0,
  counts_by_status: { no_issues_flagged: 0, pending: 1, confirmed: 0, corrected: 0, quarantined: 0 },
  items: [{
    image_id: 'images/train2017/000000000009.jpg', path: 'images/train2017/000000000009.jpg',
    thumb_url: '', width: 640, height: 480, status: 'pending',
    counts: { pending: 1, approved: 0, rejected: 0, applied: 0 },
    issue_types: ['bad_box_position'], top_priority: 0.5,
  }],
}

const mockCompare: CompareResponse = {
  before: { report_id: 'mock-before', total_images: 140, flagged_images: 75, total_issues: 126, quality_score: 46.4, issues_by_type: { missing_annotation: 31, wrong_class: 18, bad_box_position: 20 } },
  after: { report_id: 'mock-after', total_images: 138, flagged_images: 52, total_issues: 70, quality_score: 62.3, issues_by_type: { missing_annotation: 24, wrong_class: 3, bad_box_position: 9 } },
  issue_changes: { resolved: 62, remaining: 64, newly_introduced: 6 },
  note: 'Re-auditing with the same model is not independent proof.',
}
const mockVerification: Verification = {
  available: true,
  method: 'Compared corrected labels with the original untouched COCO128 labels.',
  planted_errors: 58, fixed_correctly: 29, still_wrong: 29, wrongly_changed: 2,
}
const mockAcceptance: Acceptance = {
  generated_at: new Date().toISOString(),
  report_id: 'mock',
  dataset: { name: 'mock_dataset', num_images: 140, num_annotations: 902 },
  profile: { name: 'Default', allowed_classes: null, min_box_pixels: 4, empty_label_policy: 'flag', ai_confidence: 0.7 },
  model: { name: 'fasterrcnn_mobilenet_v3_large_fpn', weights: 'COCO_V1', flag_threshold: 0.7 },
  review: { total_issues: 126, approved: 70, rejected: 12, pending: 44, coverage_pct: 65.1 },
  corrections: { applied: 31, undone: 2, by_action: { add_label: 9, change_class: 11, move_box: 9, quarantine_image: 2 } },
  unresolved: { count: 44, by_type: { near_duplicate_image: 6, missing_annotation: 30, empty_label: 8 } },
  compare: mockCompare,
  verification: mockVerification,
  limits: [
    'Images with no issues flagged are not guaranteed correct.',
    'The detector was pretrained on COCO, so the benchmark is not proof it works on unseen data.',
    'Applying a suggestion does not prove it is the right fix; a reviewer approved it.',
  ],
}

export const api = {
  isMock: USE_MOCK,
  isStatic, // true once we know there is no Python server (read-only site)

  exportDataset: (id: string, mode: ExportMode = 'corrected') =>
    USE_MOCK ? Promise.resolve(mockExport) : http<ExportResult>(`/reports/${id}/export`, post({ mode })),

  fixPreview: (id: string, issueId: string) =>
    USE_MOCK ? Promise.resolve(mockPreview) : http<FixPreview>(`/reports/${id}/issues/${issueId}/fix`),
  applyFix: (id: string, issueId: string) =>
    USE_MOCK
      ? Promise.resolve({ ...mockPreview, fix_status: 'applied', review_status: 'approved', already_applied: false, change_id: 'CHG-0001', action: 'move_box', image_status: 'corrected' } as unknown as ApplyResult)
      : http<ApplyResult>(`/reports/${id}/issues/${issueId}/apply`, post()),
  undoFix: (id: string, issueId: string) =>
    USE_MOCK
      ? Promise.resolve({ issue_id: issueId, fix_status: 'none', review_status: 'approved', change_id: 'CHG-0001', image_status: 'confirmed' } as UndoResult)
      : http<UndoResult>(`/reports/${id}/issues/${issueId}/undo`, post()),
  changes: (id: string) => http<{ items: ChangeItem[] }>(`/reports/${id}/changes`),

  gallery: (id: string, query = '') =>
    USE_MOCK ? Promise.resolve(mockGallery) : http<GalleryResponse>(`/reports/${id}/gallery${query}`),

  defaultProfile: () => http<AuditProfile>('/profile/default'),
  startAuditWithProfile: (dataset_path: string, use_ai: boolean, profile: AuditProfile) =>
    http<{ job_id: string }>('/audit', post({ dataset_path, use_ai, profile })),
  reaudit: (id: string) => http<{ job_id: string }>(`/reports/${id}/reaudit`, post()),
  compare: (id: string) =>
    USE_MOCK ? Promise.resolve(mockCompare) : http<CompareResponse>(`/reports/${id}/compare`),
  // null (not a 404) when no re-audit exists yet: for loading an earlier re-audit quietly
  compareIfAny: (id: string) =>
    USE_MOCK ? Promise.resolve(mockCompare) : http<CompareResponse | null>(`/reports/${id}/compare?if_exists=1`),
  verification: (id: string) =>
    USE_MOCK ? Promise.resolve(mockVerification) : http<Verification>(`/reports/${id}/verification`),
  acceptance: (id: string) =>
    USE_MOCK ? Promise.resolve(mockAcceptance) : http<Acceptance>(`/reports/${id}/acceptance`),
}
