export interface BBox { x1: number; y1: number; x2: number; y2: number }

export type ReviewStatus = 'pending' | 'approved' | 'rejected'
export type FixState = 'none' | 'applied'
export type ImageStatus = 'quarantined' | 'pending' | 'corrected' | 'confirmed' | 'no_issues_flagged'

export const STATUS_LABEL: Record<ImageStatus, string> = {
  no_issues_flagged: 'No issues flagged',
  pending: 'Pending',
  confirmed: 'Approved',
  corrected: 'Corrected',
  quarantined: 'Quarantined',
}

export interface StatusCounts { pending: number; approved: number; rejected: number; applied: number }

export interface GalleryItem {
  image_id: string; path: string; thumb_url: string
  width: number; height: number
  status: ImageStatus; counts: StatusCounts
  issue_types: string[]; top_priority: number
}
export interface GalleryResponse {
  total: number; limit: number; offset: number
  counts_by_status: Record<ImageStatus, number>
  items: GalleryItem[]
}

export interface FixSide { class_name: string; line_no?: number; bbox?: BBox }
export interface FixPreview {
  issue_id: string; fixable: boolean; action: string | null
  fix_status: FixState
  original: FixSide | null; suggested: FixSide | null
  reason_if_not_fixable: string | null
}
export interface ApplyResult {
  issue_id: string; fix_status: FixState; review_status: ReviewStatus
  already_applied: boolean; change_id: string; action: string
  original: FixSide | null; suggested: FixSide | null; image_status: ImageStatus
}
export interface UndoResult {
  issue_id: string; fix_status: FixState; review_status: ReviewStatus
  change_id: string; image_status: ImageStatus
}
export interface ChangeItem {
  change_id: string; issue_id: string; image_id: string; action: string
  original: FixSide | null; suggested: FixSide | null
  applied_at: string; undone_at: string | null
}

export interface AuditProfile {
  name: string
  allowed_classes: string[] | null
  min_box_pixels: number
  empty_label_policy: 'flag' | 'allow'
  ai_confidence: number
}

export type ExportMode = 'corrected' | 'clean_only'
export interface ExportResult {
  export_id: string; filename: string; size_bytes: number
  created_at: string; mode: ExportMode
  counts: {
    images_in_zip: number; labels_changed: number; quarantined_images: number
    unresolved_issues: number; images_excluded: number
  }
  download_url: string
}

export interface ReportSide {
  report_id: string; total_images: number; flagged_images: number
  total_issues: number; quality_score: number
  issues_by_type: Record<string, number>
}
export interface CompareResponse {
  before: ReportSide; after: ReportSide
  issue_changes: { resolved: number; remaining: number; newly_introduced: number }
  note: string
}
export type Verification =
  | { available: false; reason: string }
  | {
      available: true; method: string; planted_errors: number
      fixed_correctly: number; still_wrong: number; wrongly_changed: number
    }

export interface Acceptance {
  generated_at: string
  report_id: string
  dataset: { name: string; num_images: number; num_annotations: number }
  profile: AuditProfile
  model: { name: string; weights: string; flag_threshold: number }
  review: { total_issues: number; approved: number; rejected: number; pending: number; coverage_pct: number }
  corrections: { applied: number; undone: number; by_action: Record<string, number> }
  unresolved: { count: number; by_type: Record<string, number> }
  compare: CompareResponse | null
  verification: Verification | null
  limits: string[]
}
