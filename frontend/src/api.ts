// API client for server/app.py. In dev, Vite proxies /api -> http://localhost:8000.
// Set VITE_MOCK=1 to run with NO server at all: reports come from /mock_report.json,
// review decisions live in memory only, images fall back to a placeholder.
import type { AuditReport, DatasetListItem, Job, ReportListItem, ReviewStatus } from "./types";

const MOCK = import.meta.env.VITE_MOCK === "1";

// Static host (no Python server, e.g. Vercel): READ-ONLY. Saved reports come from /static-api/ and
// photos from /demo-images/<report id>/ (both written by scripts/export_static.py). Writes are off.
export const STATIC_NOTE = "Live audits and fixes run on the local app.";
let STATIC = false;
const serverUp: Promise<boolean> = MOCK ? Promise.resolve(true) : fetch("/api/health")
  .then((r) => (r.ok ? r.json() : null)).then((b) => b?.ok === true).catch(() => false) // static copy: {"ok":false}
  .then((ok) => { STATIC = !ok; return ok; });
export const whenServerChecked = () => serverUp;
export const isStatic = () => STATIC;
const staticOff = <T>(): Promise<T> => Promise.reject(new Error(STATIC_NOTE));

async function j<T>(url: string, init?: RequestInit): Promise<T> {
  const r = await fetch(url, init);
  if (!r.ok) throw new Error(`${r.status} ${await r.text()}`);
  return r.json() as Promise<T>;
}

export async function listReports(): Promise<ReportListItem[]> {
  if (MOCK) {
    const r = await getReport("mock");
    return [{ id: "mock", name: r.dataset.name, created_at: r.created_at, total_images: r.summary.total_images,
      flagged_images: r.summary.flagged_images, total_issues: r.summary.total_issues,
      quality_score: r.summary.quality_score, is_mock: true }];
  }
  if (!(await serverUp)) return j("/static-api/reports.json");
  return j("/api/reports");
}

export async function getReport(id: string): Promise<AuditReport> {
  if (!MOCK && !(await serverUp)) return j(`/static-api/reports/${encodeURIComponent(id)}.json`);
  return MOCK ? j("/mock_report.json") : j(`/api/reports/${id}`);
}

export async function setReview(reportId: string, issueId: string, status: ReviewStatus): Promise<void> {
  if (MOCK || !(await serverUp)) return; // static host: decisions stay in this page only
  await j(`/api/reports/${reportId}/issues/${issueId}`, {
    method: "PATCH", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ review_status: status }),
  });
}

// Real reports always go through the server, which reads the file from that report's own dataset
// (so injected/uploaded datasets show their own pictures). The bundled /coco128 copy is for
// VITE_MOCK=1 only.
export const imageUrl = (reportId: string, path: string) =>
  MOCK ? `/coco128/${path}`
    : STATIC ? `/demo-images/${encodeURIComponent(reportId)}/${path.split("/").map(encodeURIComponent).join("/")}`
    : `/api/reports/${encodeURIComponent(reportId)}/image?path=${encodeURIComponent(path)}`;

export const exportUrl = (reportId: string, kind: "json" | "csv") =>
  STATIC ? `/static-api/reports/${reportId}/export.${kind}` : `/api/reports/${reportId}/export.${kind}`;

export const listDatasets = async (): Promise<DatasetListItem[]> =>
  MOCK ? [] : (await serverUp) ? j("/api/datasets") : staticOff();

export const startAudit = (dataset_path: string, use_ai = true): Promise<{ job_id: string }> =>
  STATIC ? staticOff() : j("/api/audit", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ dataset_path, use_ai }) });

export function uploadAudit(file: File, use_ai = true): Promise<{ job_id: string }> {
  if (STATIC) return staticOff();
  const fd = new FormData();
  fd.append("file", file);
  return j(`/api/audit/upload?use_ai=${use_ai}`, { method: "POST", body: fd });
}

export const getJob = (id: string): Promise<Job> => j(`/api/jobs/${id}`);
