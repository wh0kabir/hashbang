# Live demo runbook

## From a clean state (Windows, Git Bash, repo root)
```
uv venv -p 3.12 .venv            # or: py -3.12 -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt
.venv/Scripts/python scripts/fetch_sample.py         # datasets/coco128 (needs internet once)
.venv/Scripts/python benchmarks/inject_errors.py     # datasets/coco128_injected
.venv/Scripts/python scripts/make_demo20.py          # datasets/demo20 (20 photos, 12 planted errors)
.venv/Scripts/python -m uvicorn server.app:app --port 8000
```
Do the install the day before: on a fresh venv it took about 24 minutes, mostly the PyTorch download. It was tested on Python 3.12: no broken requirements, CPU-only torch 2.16.0, 69 tests pass. Open http://localhost:8000. The detector weights are cached in `~/.cache/torch/hub/checkpoints/`. Run one audit before the demo so no internet is needed on stage.

## Warm or cold audit of demo20
- **Warm (about 6 s):** predictions for these photos are already in `.cache/predictions/`.
- **Cold (about 18 s on CPU):** stop the server, then `mv .cache/predictions .cache/predictions.keep`. Restore it afterwards.
- **Clean state:** `rm -rf runs/*` removes review decisions, fixes, exports and test runs.

## 5-minute pitch: open in this order
1. Dashboard: set rules (profile), run an audit on `datasets/demo20`.
2. Overview of the `coco128_injected` report (117 suspected issues).
3. Review: one wrong-class flag. Show Original vs Suggested, Apply, Undo, then A/R/J/K.
4. Gallery tabs.
5. Reports: Download cleaned dataset, then Re-audit, then Before/After.
6. Acceptance report (print).
7. Limits: 46/58 planted errors found; blind apply fixes 32/58 and makes 61 unplanted changes, so a person approves.

## If anything fails
- Use the saved `coco128_injected` report (`demo-injected`). It needs no audit.
- Keep a pre-downloaded cleaned ZIP and the acceptance print-out on the laptop.
- Fallback code: `git checkout freeze-fallback`.
