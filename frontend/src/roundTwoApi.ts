import type {
  ApplyResult, ChangeItem, ExportMode, ExportResult, FixPreview,
  GalleryResponse, UndoResult, AuditProfile,
} from './roundTwoTypes'

const USE_MOCK = true // set to false when Kabir's endpoints are live
const BASE = '/api'

async function http<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(BASE + path, init)
  if (!r.ok) {
    let msg = `Request failed (${r.status})`
    try { msg = (await r.json()).detail?.message ?? msg } catch { /* keep default */ }
    throw new Error(msg)
  }
  return r.json()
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

export const api = {
  isMock: USE_MOCK,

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
}
