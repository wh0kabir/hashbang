# Reproducing the DataLens Round 2 Evaluation

All experiments run inside `DATALENS_ROOT\round2-local\antigravity\` using the project virtual environment `DATALENS_ROOT\datalens-ai\.venv\Scripts\python.exe`, without modifying `hashbang/`, `datalens-ai/`, or existing `round2-local/` files.

## Prerequisites

- Python venv: `DATALENS_ROOT\datalens-ai\.venv\Scripts\python.exe` (PyTorch `2.15.0+cpu`, torchvision `0.29.2+cpu`, Pillow `13.0.0`)
- Read-only repo: `DATALENS_ROOT\hashbang\`
- Torch weights & prediction cache: `round2-local/torch/` and `round2-local/.cache/predictions/`
- Penn-Fudan dataset archive: `round2-local/Penn.zip` (170 images)

## Commands by Phase

```powershell
$PY = "DATALENS_ROOT\datalens-ai\.venv\Scripts\python.exe"
$AG = "DATALENS_ROOT\round2-local\antigravity"

# Phase 1 & Phase 3: Model Comparison (MobileNetV3 vs ResNet-50) & 7-Seed Robustness
& $PY "$AG\run_phase3.py"
& $PY "$AG\bench_models.py"
& $PY "$AG\build_phase1_phase3.py"
# -> Outputs: phase1_phase3_results.json, MODEL_COMPARISON.md

# Phase 2 & Phase 5: Error Analysis, False-Alarm Ablation & Correction Accuracy
& $PY "$AG\exp_correction_and_false_alarms.py"
# -> Output: phase2_phase5_results.json

# Phase 4: Penn-Fudan Independent Validation (all 170 images: 40 seed137 + 130 held-out)
& $PY "$AG\exp_penn_fudan.py"
# -> Outputs: phase4_penn_results.json, INDEPENDENT_EVALUATION.md

# Phase 7 & 8: Regenerate all 6 Pillow PNG charts
& $PY "$AG\generate_charts.py"
# -> Outputs: charts/*.png
```

## Phase 6 (Downstream Training Colab Notebook)

- Local hardware feasibility assessment is recorded in [phase6_training_feasibility.json](phase6_training_feasibility.json).
- To run the 3-arm YOLOv8n controlled experiment (`Model A` corrupted vs. `Model B` DataLens-corrected vs. `Model C` clean reference), upload [cloud_training/downstream_training_colab_v2.ipynb](cloud_training/downstream_training_colab_v2.ipynb) to Google Colab with a **T4 GPU** runtime and run all cells.

## Verification

```powershell
# Confirm hashbang/ is completely clean and untouched
git -C "DATALENS_ROOT\hashbang" status
```
