# DataLens AI

**Better Data. Better Models.**

DataLens AI audits computer-vision training datasets (YOLO format) for labelling mistakes. It combines simple rule checks with a pretrained object detector, ranks every *suspected* issue by priority, and gives a human reviewer a fast web workspace to approve or reject each one. We measure its accuracy against mistakes we planted ourselves.

Built for **NovaStark Hacks 2026** (Round 1).

## Quickstart

Needs Python 3.10+ (3.12 recommended). No GPU needed.

```bash
git clone https://github.com/wh0kabir/hashbang.git datalens-ai
cd datalens-ai
python -m venv .venv
source .venv/bin/activate              # Windows: .venv\Scripts\activate
pip install -r requirements.txt        # includes PyTorch, the biggest download
python scripts/fetch_sample.py         # downloads the 128-image sample dataset (~7 MB)

python -m backend.pipeline datasets/coco128 --out runs/coco128      # full audit (rules + AI)
python -m backend.pipeline datasets/coco128 --out runs/fast --no-ai # rules only, a few seconds

uvicorn server.app:app --port 8000     # then open http://localhost:8000
```

The web UI is pre-built in `frontend/dist`, so only Python is needed to run it. To work on the UI: `cd frontend && npm install && npm run dev` (Node 20+, opens on port 5173 and talks to the server on 8000).

Run the tests with `pytest`.

**Just want to see it?** Skip the audit commands: start the server and open http://localhost:8000. A precomputed real audit of coco128 (`demo/audit_report.json`) loads automatically, with AI-found missing labels, wrong classes and misplaced boxes in the Review tab.

> **About the photos in the demo:** the 128 coco128 sample photos bundled in `frontend/public/coco128/` are there only to illustrate the review workspace (so boxes can be drawn on a real picture without downloading anything). They are not our data and not part of the product; for your own dataset the server shows your own images.

## What it detects

| Check | How | Source | Default severity |
|---|---|---|---|
| Missing label | detector is >= 70% confident about an object that no label overlaps (IoU < 0.1) | AI | by confidence |
| Wrong class | a confident detection overlaps a label well (IoU >= 0.5) but names a different class | AI | by confidence |
| Badly placed box | same-class detection nearby, but the boxes only overlap 0.1-0.5 IoU | AI | by confidence |
| Exact duplicate | identical file bytes (MD5 fingerprint) | rules | medium |
| Near-duplicate | perceptual hash (pHash, 64 bits) differs by <= 5 bits | rules | medium (<= 2 bits) / low |
| Invalid box | box outside the image by more than 0.1%, or zero/negative size | rules | high |
| Tiny box | box under 4 pixels wide or tall | rules | low |
| Malformed label line | wrong number of values, non-numeric, unknown class id | rules (loader) | high |
| Broken image | file cannot be decoded | rules (loader) | high |
| Empty label | image has no boxes at all | rules | low |

Every issue gets a priority score from 0 to 1. Rule issues: high 0.9, medium 0.5, low 0.2. AI issues: detector confidence x weight (missing 1.0, wrong class 0.9, misplaced 0.6). The review queue is sorted by this score.

**Quality score** = 100 x (1 - images with at least one issue / total images).

## Architecture

```
dataset folder (YOLO)  or  uploaded ZIP (backend/upload.py, zip-slip safe)
        |
        v
backend/dataset.py   load_yolo_dataset   -> images, labels, load-time issues (malformed / corrupt)
        |
        +--> backend/rules.py      run_rule_checks  -> duplicates, near-duplicates, invalid, empty
        +--> ai_engine/verify.py   verify_images    -> missing, wrong class, misplaced (pretrained detector)
        |
        v
backend/pipeline.py  run_audit   -> numbered, ranked issues + summary -> audit_report.json
        |
        v
server/app.py (FastAPI)  -> reports, images, review decisions, CSV/JSON export, audit jobs
        |
        v
frontend/ (React + TypeScript)  -> dashboard, overview, review workspace, reports
```

All modules exchange data through one contract, `shared/schema.py` (Pydantic models), so they could be built in parallel and tested independently.

## Measured results

Real run on `coco128_injected` (128 coco128 images + 12 planted copies, 58 planted mistakes, CPU, `fasterrcnn_mobilenet_v3_large_fpn`, flag threshold 0.7). Full table and threshold sweep: [`benchmarks/results.md`](benchmarks/results.md).

| Issue type | Planted | Found | Recall | Precision (lower bound) |
|---|---:|---:|---:|---:|
| Broken image | 4 | 4 | 100% | 100% |
| Exact duplicate | 6 | 6 | 100% | 100% |
| Near-duplicate | 6 | 6 | 100% | 100% |
| Invalid box | 6 | 6 | 100% | 66.7% |
| Wrong class | 12 | 10 | 83.3% | 52.6% |
| Badly placed box | 12 | 9 | 75.0% | 28.1% |
| Missing label | 12 | 5 | 41.7% | 13.5% |
| **Overall** | **58** | **46** | **79.3%** | **39.3%** |

Round 2 comparison against commit `057bf0e` with the same cached predictions and threshold: matches rose from 43 to 46, flags fell from 126 to 117, and F1 rose from 46.7% to 52.6%. The verifier now uses the rule engine's edge tolerance and checks loose overlap within each class. Strong cross-class overlaps still qualify for wrong-class review. The rerun took 6.82 seconds with cached predictions. The saved demo reports in `demo/` were regenerated with this engine on 19 Dec 2026 (coco128: 73 issues; coco128_injected: 117 issues).

Missing-label recall remains the weakest category. The 71 unmatched flags may include natural dataset issues and false alarms. Precision is measured against planted errors only.

How we measure: `benchmarks/inject_errors.py` copies coco128 and plants 58 known mistakes with a fixed seed (12 missing labels, 12 wrong classes, 12 misplaced boxes, 6 exact duplicates, 6 near-duplicates, 4 broken images, 6 invalid boxes), writing `benchmarks/ground_truth.json`. We audit the broken copy and `benchmarks/evaluate.py` compares the flags with the ground truth (precision, recall, F1 per type, time per image).

```bash
python benchmarks/inject_errors.py
python -m backend.pipeline datasets/coco128_injected --out runs/injected
python benchmarks/evaluate.py
```

**Honest limits**
- The detector is pretrained on COCO, and coco128 images come from COCO, so the detector has probably seen them. Recall on this benchmark is therefore optimistic. Next step: evaluate on a dataset the model has never seen.
- coco128 has its own natural labelling mistakes, so a flag that is not in our ground truth may still be a real problem. Our precision figure is a lower bound.
- The AI checks only cover the 80 object classes the detector knows.
- We have not yet shown that cleaning a dataset with DataLens improves a trained model. That is planned for Round 2.
- Flags are *suspected* issues for human review, not confirmed errors.

## Additional checks

Supporting evidence only. It does not replace the main benchmark above, which stays the source for our headline numbers. Details and limits: [`benchmarks/results_extra.md`](benchmarks/results_extra.md).

- **Penn-Fudan (photos outside COCO128, pedestrians only):** on 130 held-out images the AI found 115 of 130 deleted pedestrian labels (88.5%). It also raised 129 extra flags on 68 of 170 images (40%), mostly small background people. One class only.
- **MobileNet vs ResNet-50 (4 seeds, 232 planted errors):** ResNet-50 found more (82.3% vs 77.2%) but raised far more flags (804 vs 494) and is about 5× slower on CPU (projected from a 3-image sample). MobileNet stays the detector.
- **Threshold 0.8 is an option, not the default:** it cut flags from 494 to 367 and found 4 fewer planted errors. The default stays 0.7.

Roadmap: Train before vs after cleaning: not yet shown.

## Project layout

```
shared/       schema.py (the data contract), COCO class names
backend/      dataset.py (loader), rules.py (rule checks), pipeline.py (CLI + run_audit), upload.py
ai_engine/    detector.py, verify.py
server/       app.py (FastAPI)
frontend/     React + TypeScript app (dist/ = built version)
benchmarks/   inject_errors.py, evaluate.py, README.md (ground-truth format)
scripts/      fetch_sample.py, make_fixture.py
tests/        pytest suite
docs/         module explanations, plan, checklist
```

## Third-party components

| Component | Use | Licence |
|---|---|---|
| PyTorch / TorchVision | pretrained Faster R-CNN detector (COCO weights) | BSD-3-Clause |
| FastAPI, Uvicorn | web server | MIT, BSD-3-Clause |
| Pydantic | data contract and validation | MIT |
| Pillow | image decoding | MIT-CMU (HPND) |
| ImageHash | perceptual hashing | BSD-2-Clause |
| NumPy, Pandas, OpenCV (headless), PyYAML, pytest | utilities | BSD / Apache-2.0 / MIT |
| React, Vite, Tailwind CSS, Recharts, lucide-react | web UI | MIT / ISC |
| coco128 sample dataset | demo and benchmark data, downloaded by `scripts/fetch_sample.py`; a copy of its 128 photos (no labels) is bundled in `frontend/public/coco128/` for illustration only | distributed by Ultralytics (GPL-3.0 per its README); COCO annotations CC BY 4.0; images under Flickr terms |

## Development

AI coding assistants (Claude and AI chat tools) were used during development. Every module is explained in plain English in `docs/modules/`.

## Licence

MIT (see `LICENSE`).

## Changes since Round 1

- **Fix workflow:** preview, apply, undo and a correction log for wrong-class, misplaced-box and missing-label flags; corrupt or invalid files can be quarantined. Fixes live in `runs/<id>/`; the original dataset is never written.
- **Export:** a cleaned YOLO ZIP with fixes applied, a `quarantine/` folder, `corrections_manifest.json`, `unresolved_issues.csv` and a README. Untouched label files are byte-identical copies.
- **Audit profile:** allowed classes, minimum box size, empty-label policy and AI confidence. The same photos give different results under different profiles, and each flag says which rule applied.
- **Re-audit, before/after, independent check and acceptance report.**
- **Gallery, redesigned UI with light/dark themes, and a read-only static site** when no Python server is available.
- **Real numbers** (regenerated 19 Dec 2026): coco128 has 128 images and 73 suspected issues. coco128_injected has 140 images and 117 suspected issues; it finds 46 of 58 planted errors (recall 79.3%, precision lower bound 39.3%).

**Limits.** The detector is COCO-pretrained and coco128 is COCO-derived, so these numbers are optimistic. The benchmark uses planted errors, not real-world mistakes. Applying every suggestion blindly fixes 32 of 58 planted errors and makes 61 changes that were not planted, so a reviewer must approve each fix.
