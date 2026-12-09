# DataLens AI - project brief (Claude Code reads this every session)

**What we are building:** an AI-assisted quality auditor for computer-vision training datasets in YOLO format. It finds likely annotation problems, ranks them for human review, and reports measured precision/recall against known injected errors.
**Hackathon:** NovaStark Hacks 2026, Round 1. Deadline Thu 10 Dec 2026, 11:59 PM IST. Internal deadline 9 PM. Pure software, no hardware. Jury will question the implementation, so every line must be something its owner can explain.
**Tagline:** Better Data. Better Models.

## Architecture (contract-first)

```
dataset (YOLO folder or ZIP)
   -> backend.dataset.load_yolo_dataset   -> DatasetInfo, ImageRecord[], load-time Issues
   -> backend.rules.run_rule_checks       -> Issues (duplicates, near-duplicates, invalid labels, empty labels)
   -> ai_engine.verify.verify_images      -> Issues (missing, wrong class, bad box) + fills ImageRecord.predictions
   -> backend.pipeline.run_audit          -> AuditReport  (shared/schema.py)  -> audit_report.json
   -> server/app.py (FastAPI) stores/serves reports, images, review decisions, exports (REST, see server/app.py)
   -> frontend/ (React + TypeScript) renders the AuditReport: dashboard, review workspace, export
benchmarks/: inject known errors -> run audit -> evaluate.py -> precision / recall / time
```

`shared/schema.py` is THE contract. Pydantic models. Read it before writing any code. Add fields with defaults; never rename/remove without telling the team.

## Ownership (one person per folder - do not edit another owner's files; ask)

| Owner | Folders |
|---|---|
| A - React frontend, `frontend/dist` build, clean-install test | `frontend/` |
| B - rule checks, benchmark data, README, PPT, demo video | `backend/rules.py`, `backend/upload.py`, `benchmarks/inject_errors.py`, `tests/test_backend_rules.py`, `README.md`, `docs/` (PPT, video script) |
| C - loader, AI engine, pipeline, evaluation, server, integration, final submission | `backend/dataset.py`, `backend/pipeline.py`, `ai_engine/`, `benchmarks/evaluate.py`, `server/`, `tests/test_ai*.py`, `tests/test_backend_loader.py`, `tests/test_server.py` |

Step-by-step tasks per role: `docs/TASKS.md`. Prompts: `docs/prompts/`.

## Stack
Backend: Python 3.12, FastAPI + Uvicorn, Pandas, NumPy, Pillow, ImageHash, OpenCV (headless), PyTorch + TorchVision (pretrained Faster R-CNN, COCO weights), Pydantic v2, PyYAML, Pytest.
Frontend: React 18 + TypeScript + Vite, Tailwind CSS, Recharts, lucide-react (Node 20+). The built app (`frontend/dist`) is committed so judges only need Python: FastAPI serves it.
Run from the repo root: `uvicorn server.app:app --reload --port 8000` (API + built UI), `cd frontend && npm run dev` (UI dev server on :5173, proxies /api), `pytest`, `python -m backend.pipeline ...`. Frontend-only dev with no server: `VITE_MOCK=1 npm run dev`.

## Hard rules
1. **No made-up numbers.** Every metric shown in the UI/PPT/README comes from a real run (`audit_report.json`, `benchmarks/results.json`). `shared/sample_audit_report.json` is MOCK - never quote it.
2. **No model training.** Pretrained detector only. Detections are *suspected* issues for human review, never "confirmed errors".
3. **No hardware, no paid APIs, no secrets in git.** Budget is INR 0.
4. **Never crash on bad input.** Malformed labels/corrupt images become Issues, not exceptions.
5. **Original work, visible history.** Commit small and often with meaningful messages from your own machine; fresh repo only; document every external library/dataset/model in README (see `docs/CHECKLIST.md`).
6. **Honest limits.** The detector is COCO-pretrained and coco128 is COCO-derived, so the model has likely seen these images; recall on it is optimistic. Say so in the PPT and README.
7. Keep it simple. This is a 28-hour prototype. Prefer boring, working code over clever code. If a P1/P2 feature is eating time, cut it.

## Definition of working (Round 1)
Pick a YOLO dataset (bundled coco128 or uploaded ZIP) -> one click audit -> dashboard with real metrics -> review queue sorted by priority -> image view with label boxes vs AI boxes -> approve/reject -> export report. Plus measured precision/recall on an error-injected copy of coco128.

## Working style for AI-assisted sessions (Claude Code or any AI chat)
- First read `shared/schema.py` and your prompt in `docs/prompts/`.
- Propose a short plan, then implement step by step. Run `pytest` and the real code on real data (coco128) before declaring a step done.
- Commit after each working step. Do not commit `datasets/`, `.cache/`, `runs/`.
- When finished with a module, write `docs/modules/<module>.md`: what it does, how it works, key thresholds and why, known limits, 5 likely jury questions with answers - in plain English for the owner to read and learn.
