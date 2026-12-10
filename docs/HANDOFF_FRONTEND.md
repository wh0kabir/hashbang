# DataLens AI — Frontend & FastAPI Integration Handoff (Role C -> Role A)

## 1. Git Branch & PR Links
- **Feature branch:** `https://github.com/wh0kabir/hashbang/tree/feature/ai-engine`
- **Pull Request creation URL:** `https://github.com/wh0kabir/hashbang/pull/new/feature/ai-engine`

## 2. Backend Startup Command
From the repository root:
```bash
python -m uvicorn server.app:app --port 8000
```
(Add `--reload` during local development.)

## 3. Dataset Preparation Command
Download the bundled COCO128 sample dataset (gitignored under `datasets/coco128/`):
```bash
python scripts/fetch_sample.py
```

## 4. Current Report ID & Status
- **Currently available report ID:** `"mock"` (`shared/sample_audit_report.json`), which already points to `"root": "datasets/coco128"` so real COCO128 images are served via `/api/reports/mock/image`.
- **Blocked for real integrated `audit_report.json`:** `POST /api/audit` currently returns `status: "error"` (`ModuleNotFoundError: No module named 'backend'`) because `backend/dataset.py`, `backend/rules.py`, and `backend/pipeline.py` have not yet been pushed to `main` by Role B. Once Role B pushes `backend/`, `POST /api/audit` will generate real `runs/<dataset>-<timestamp>/audit_report.json` reports automatically.

## 5. Verified API Endpoints (`server/app.py` & `frontend/src/api.ts`)
All endpoints below were verified live against `uvicorn server.app:app --port 8000`:
- `GET /api/health` -> `200 {"ok": true}`
- `GET /api/datasets` -> `200 [{"path": "datasets/coco128", "name": "coco128", "num_images": 128}]`
- `GET /api/reports` -> `200` list of available reports (`mock`, `demo`, and `runs/*/audit_report.json`)
- `GET /api/reports/{report_id}` -> `200` `AuditReport` JSON
- `GET /api/reports/{report_id}/image?path=<rel_path>` -> `200` JPEG/PNG file (verified serving `images/train2017/000000000009.jpg`, 62,835 bytes)
- `PATCH /api/reports/{report_id}/issues/{issue_id}` -> body `{"review_status": "approved" | "rejected" | "pending"}`; persisted in `runs/{report_id}/reviews.json`
- `GET /api/reports/{report_id}/export.json` -> downloadable JSON reflecting persisted review decisions
- `GET /api/reports/{report_id}/export.csv` -> downloadable CSV sorted by `-priority_score` reflecting persisted review decisions
- `POST /api/audit` -> body `{"dataset_path": "datasets/coco128", "use_ai": true}` -> returns `{"job_id": "..."}`
- `GET /api/jobs/{job_id}` -> returns `{"job_id", "status", "progress", "message", "report_id"}`

## 6. Disabling `VITE_MOCK=1`
In `frontend/src/api.ts`, mock mode is controlled by:
```ts
const MOCK = import.meta.env.VITE_MOCK === "1";
```
To connect to the real FastAPI server:
1. Run `uvicorn server.app:app --port 8000` in one terminal.
2. Ensure Vite proxies `/api` -> `http://localhost:8000` in `frontend/vite.config.ts`.
3. Start Vite **without** `VITE_MOCK=1` (e.g., `npm run dev`, or set `VITE_MOCK=0` in `frontend/.env.local`).

## 7. Displaying Real Images
Use `imageUrl(reportId, image.path)` from `frontend/src/api.ts`:
```ts
export const imageUrl = (reportId: string, path: string) =>
  `/api/reports/${reportId}/image?path=${encodeURIComponent(path)}`;
```
Overlay normalized `[0, 1]` `BBox` coordinates (`x1, y1, x2, y2`) using an SVG overlay sized to the rendered image.

## 8. Remaining Integration Blockers
- Role B (`backend/dataset.py`, `backend/rules.py`, `backend/pipeline.py`, `benchmarks/inject_errors.py`) is not yet pushed to `origin/main`.
- Role A's Dashboard & Reports pages are not yet pushed to `origin/main` or a frontend branch.
