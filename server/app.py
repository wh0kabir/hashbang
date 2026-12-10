"""DataLens AI - thin FastAPI server (owner: C; Role A's frontend talks to it).

    uvicorn server.app:app --reload --port 8000

It wraps backend.pipeline.run_audit, stores reports under runs/<id>/, serves
images, persists review decisions and exports. In production it also serves
the built React app from frontend/dist, so judges only need Python.

Report ids:  "mock" = shared/sample_audit_report.json (fake numbers!),
             "demo" = demo/audit_report.json (precomputed real run),
             "demo-injected" = demo/injected_report.json (real run on the planted-error benchmark),
             anything else = runs/<id>/audit_report.json
"""
from __future__ import annotations

import csv
import io
import json
import os
import re
import shutil
import tempfile
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from shared.schema import AuditReport, ReviewStatus, load_report, save_report

ROOT = Path(__file__).resolve().parent.parent
# Vercel's project folder is read-only; only /tmp is writable there (and it is not permanent).
RUNS = Path("/tmp/datalens-runs") if os.environ.get("VERCEL") else ROOT / "runs"
DATASETS = ROOT / "datasets"
DEMO_REPORT = ROOT / "demo" / "audit_report.json"
DEMO_INJECTED = ROOT / "demo" / "injected_report.json"  # real audit of the 58-planted-error benchmark copy
MOCK_REPORT = ROOT / "shared" / "sample_audit_report.json"
DIST = ROOT / "frontend" / "dist"
BUNDLED_SAMPLES = ROOT / "frontend" / "public" / "coco128"  # 128 coco128 photos for the demo
ID_RE = re.compile(r"^[A-Za-z0-9_-][A-Za-z0-9_.-]*$")  # no leading dot: blocks "." and ".."

app = FastAPI(title="DataLens AI")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------- helpers ----------
def _report_path(report_id: str) -> Path:
    if not ID_RE.match(report_id):
        raise HTTPException(400, "bad report id")
    if report_id == "mock":
        return MOCK_REPORT
    if report_id == "demo":
        return DEMO_REPORT
    if report_id == "demo-injected":
        return DEMO_INJECTED
    return RUNS / report_id / "audit_report.json"


def _reviews_path(report_id: str) -> Path:
    return RUNS / report_id / "reviews.json"


def _load(report_id: str) -> AuditReport:
    path = _report_path(report_id)
    if not path.exists():
        raise HTTPException(404, f"report '{report_id}' not found")
    report = load_report(path)
    rp = _reviews_path(report_id)
    if rp.exists():
        reviews = json.loads(rp.read_text(encoding="utf-8"))
        for issue in report.issues:
            if issue.issue_id in reviews:
                issue.review_status = ReviewStatus(reviews[issue.issue_id])
    return report


def _resolve_dataset_dir(path: str) -> Path:
    p = (ROOT / path).resolve()
    allowed = [DATASETS.resolve(), (RUNS / "uploads").resolve()]
    if not any(p == a or a in p.parents for a in allowed) or not p.is_dir():
        raise HTTPException(400, "dataset_path must be a folder under datasets/")
    return p


# ---------- reports ----------
@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/reports")
def list_reports():
    out = []
    candidates = [("mock", MOCK_REPORT), ("demo", DEMO_REPORT), ("demo-injected", DEMO_INJECTED)]
    if RUNS.exists():
        candidates += [(d.name, d / "audit_report.json") for d in sorted(RUNS.iterdir()) if d.is_dir()]
    for rid, path in candidates:
        if not path.exists():
            continue
        try:
            r = load_report(path)
        except Exception:
            continue
        out.append({
            "id": rid, "name": r.dataset.name, "created_at": r.created_at,
            "total_images": r.summary.total_images, "flagged_images": r.summary.flagged_images,
            "total_issues": r.summary.total_issues, "quality_score": r.summary.quality_score,
            "is_mock": rid == "mock",
        })
    return out


@app.get("/api/reports/{report_id}")
def get_report(report_id: str):
    return JSONResponse(json.loads(_load(report_id).model_dump_json()))


class ReviewBody(BaseModel):
    review_status: ReviewStatus


@app.patch("/api/reports/{report_id}/issues/{issue_id}")
def set_review(report_id: str, issue_id: str, body: ReviewBody):
    report = _load(report_id)
    if not any(i.issue_id == issue_id for i in report.issues):
        raise HTTPException(404, "issue not found")
    rp = _reviews_path(report_id)
    rp.parent.mkdir(parents=True, exist_ok=True)
    reviews = json.loads(rp.read_text(encoding="utf-8")) if rp.exists() else {}
    reviews[issue_id] = body.review_status.value
    rp.write_text(json.dumps(reviews, indent=2), encoding="utf-8")
    return {"issue_id": issue_id, "review_status": body.review_status.value}


@app.get("/api/reports/{report_id}/image")
def get_image(report_id: str, path: str):
    report = _load(report_id)
    # 1st choice: the report's own dataset. Fallback: the coco128 sample photos bundled with the
    # frontend, so the demo shows pictures even before `python scripts/fetch_sample.py` is run.
    for root in ((ROOT / report.dataset.root).resolve(), BUNDLED_SAMPLES.resolve()):
        f = (root / path).resolve()
        if root in f.parents and f.is_file():
            return FileResponse(f)
    raise HTTPException(404, "image not found")


@app.get("/api/reports/{report_id}/export.json")
def export_json(report_id: str):
    r = _load(report_id)
    return Response(r.model_dump_json(indent=2), media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="{report_id}_report.json"'})


@app.get("/api/reports/{report_id}/export.csv")
def export_csv(report_id: str):
    r = _load(report_id)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["issue_id", "image", "type", "source", "severity", "priority", "confidence",
                "class", "suggested_class", "related_image", "review_status", "message"])
    for i in sorted(r.issues, key=lambda x: -x.priority_score):
        w.writerow([i.issue_id, i.image_id, i.type.value, i.source.value, i.severity.value,
                    round(i.priority_score, 3), "" if i.confidence is None else round(i.confidence, 3),
                    i.class_name or "", i.suggested_class or "", i.related_image_id or "",
                    i.review_status.value, i.message])
    return Response(buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{report_id}_issues.csv"'})


# ---------- datasets + audit jobs ----------
@app.get("/api/datasets")
def list_datasets():
    if not DATASETS.exists():
        return []
    return [{"path": f"datasets/{d.name}", "name": d.name,
             "num_images": sum(1 for _ in d.rglob("*.jpg")) + sum(1 for _ in d.rglob("*.png"))}
            for d in sorted(DATASETS.iterdir()) if d.is_dir() and ((d / "images").exists() or (d / "data.yaml").exists())]


JOBS: dict[str, dict] = {}
_pool = ThreadPoolExecutor(max_workers=1)


def _run_job(job_id: str, dataset_dir: Path, use_ai: bool) -> None:
    job = JOBS[job_id]

    def progress(frac: float, msg: str) -> None:
        job.update(progress=round(float(frac), 3), message=msg)

    try:
        job.update(status="running", message="Starting")
        from backend.pipeline import run_audit  # lazy: server must start even before the pipeline exists

        report = run_audit(dataset_dir, use_ai=use_ai, progress=progress)
        rid = f"{dataset_dir.name}-{time.strftime('%Y%m%d-%H%M%S')}"
        save_report(report, RUNS / rid / "audit_report.json")
        job.update(status="done", progress=1.0, report_id=rid, message="Done")
    except NotImplementedError:
        job.update(status="error", message="The audit pipeline is not implemented yet.")
    except Exception as e:  # surface any failure to the UI instead of dying silently
        job.update(status="error", message=f"{type(e).__name__}: {e}")


class AuditBody(BaseModel):
    dataset_path: str
    use_ai: bool = True


def _start(dataset_dir: Path, use_ai: bool) -> dict:
    job_id = uuid.uuid4().hex[:10]
    JOBS[job_id] = {"job_id": job_id, "status": "queued", "progress": 0.0, "message": "Queued", "report_id": None}
    _pool.submit(_run_job, job_id, dataset_dir, use_ai)
    return {"job_id": job_id}


@app.post("/api/audit")
def start_audit(body: AuditBody):
    return _start(_resolve_dataset_dir(body.dataset_path), body.use_ai)


@app.post("/api/audit/upload")
def upload_and_audit(file: UploadFile = File(...), use_ai: bool = True):
    # plain def (not async): copying/extracting is blocking work, FastAPI runs it in a thread pool
    try:
        from backend.upload import extract_zip_safely
    except ImportError:
        raise HTTPException(501, "ZIP upload is not available yet")
    dest = RUNS / "uploads" / uuid.uuid4().hex[:8]
    dest.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(suffix=".zip", delete=False) as tmp:
        shutil.copyfileobj(file.file, tmp)
    try:
        root = extract_zip_safely(Path(tmp.name), dest)
    except Exception as e:
        shutil.rmtree(dest, ignore_errors=True)
        raise HTTPException(400, f"invalid ZIP: {e}")
    finally:
        Path(tmp.name).unlink(missing_ok=True)  # the uploaded copy is no longer needed
    return _start(Path(root), use_ai)


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str):
    if job_id not in JOBS:
        raise HTTPException(404, "job not found")
    return JOBS[job_id]


# ---------- serve the built React app (production / judges) ----------
if DIST.exists():
    app.mount("/", StaticFiles(directory=DIST, html=True), name="web")
