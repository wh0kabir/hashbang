import type { GalleryItem, Fix, AuditProfile } from './roundTwoTypes';

const USE_MOCK = true; // set to false when Kabir's endpoints are ready

const mockGallery: GalleryItem[] = [
  { imageId: '000000000009', bucket: 'pending', issueCount: 2 },
  { imageId: '000000000025', bucket: 'unflagged', issueCount: 0 },
  { imageId: '000000000030', bucket: 'corrected', issueCount: 1 },
];

async function http<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(path, init);
  if (!r.ok) throw new Error(`${path} failed: ${r.status}`);
  return r.json();
}

const post = (body: unknown): RequestInit => ({
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(body),
});

export const api = {
  gallery: () => USE_MOCK ? Promise.resolve(mockGallery) : http<GalleryItem[]>('/api/gallery'),
  applyFix: (issueId: string) =>
    USE_MOCK
      ? Promise.resolve({ issueId, status: 'applied' } as Fix)
      : http<Fix>('/api/fixes/apply', post({ issueId })),
  undoFix: (issueId: string) =>
    USE_MOCK
      ? Promise.resolve({ issueId, status: 'approved' } as Fix)
      : http<Fix>('/api/fixes/undo', post({ issueId })),
  runAudit: (profile: AuditProfile) =>
    USE_MOCK ? Promise.resolve({ ok: true }) : http('/api/audit', post(profile)),
  cleanedDatasetUrl: (reportId: string) =>
    `/api/reports/${reportId}/export/cleaned`, // placeholder, Kabir will confirm the real path
};
