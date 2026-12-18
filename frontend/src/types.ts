// Mirrors shared/schema.py. If the Python schema changes, change this file too.
// Boxes are NORMALISED xyxy (0-1, origin top-left): multiply by image width/height to draw.

export type IssueType =
  | "missing_annotation"
  | "wrong_class"
  | "bad_box_position"
  | "duplicate_image"
  | "near_duplicate_image"
  | "corrupt_image"
  | "invalid_annotation"
  | "empty_label";

export type Severity = "high" | "medium" | "low";
export type ReviewStatus = "pending" | "approved" | "rejected"; // approved = real error, rejected = false alarm
export type Source = "rules" | "ai";

export interface BBox { x1: number; y1: number; x2: number; y2: number }

export interface Annotation { class_id: number; class_name: string; bbox: BBox; line_no?: number | null }
export interface Prediction { class_id: number; class_name: string; confidence: number; bbox: BBox }

export interface ImageRecord {
  image_id: string;
  path: string; // relative to dataset root; load via imageUrl(reportId, path)
  width: number | null;
  height: number | null;
  annotations: Annotation[];
  predictions: Prediction[];
}

export interface Issue {
  issue_id: string;
  image_id: string;
  type: IssueType;
  source: Source;
  severity: Severity;
  priority_score: number;
  confidence: number | null;
  class_name: string | null;
  suggested_class: string | null;
  bbox: BBox | null;
  suggested_bbox: BBox | null;
  related_image_id: string | null;
  message: string;
  review_status: ReviewStatus;
  fixable?: boolean;
  fix_action?: "add_label" | "change_class" | "move_box" | "quarantine_image" | null;
  fix_status?: "none" | "applied";
  rule_applied?: string | null;
}

export interface DatasetInfo {
  name: string; root: string; class_names: string[];
  num_images: number; num_annotations: number; class_distribution: Record<string, number>;
}
export interface ModelInfo { name: string; weights: string; device: string; flag_threshold: number; seconds_per_image: number | null }
export interface Summary {
  total_images: number; flagged_images: number; total_issues: number;
  issues_by_type: Record<string, number>; issues_by_severity: Record<string, number>;
  quality_score: number; processing_seconds: number;
}
export interface AuditReport {
  schema_version: string; created_at: string;
  dataset: DatasetInfo; model: ModelInfo | null; summary: Summary;
  images: ImageRecord[]; issues: Issue[];
}

// ---- API-only shapes (server/app.py) ----
export interface ReportListItem {
  id: string; name: string; created_at: string; total_images: number;
  flagged_images: number; total_issues: number; quality_score: number; is_mock: boolean;
}
export interface DatasetListItem { path: string; name: string; num_images: number; class_names?: string[] }
export interface Job {
  job_id: string; status: "queued" | "running" | "done" | "error";
  progress: number; message: string; report_id: string | null;
}
