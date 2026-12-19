# DataLens AI | Experimental results for Team Hashbang

Reference only. No merge required. These experiments were prepared with Codex and Antigravity. The application and official benchmark remain unchanged. Use benchmarks/results.md on main for the presentation.

## Review workload

[Model and seed results](antigravity/phase1_phase3_results.json) · [Six charts](antigravity/charts) · [Correction analysis](antigravity/phase2_phase5_results.json)

On seeds 42, 137, 311 and 907, each with 58 planted errors, the stricter MobileNet filter removed 127 review flags while missing four additional planted errors. Precision here counts only matches to injected errors. Unmatched flags require inspection.

| Detector / filter | Found | Flags | Recall | Precision lower bound | F1 |
|---|---:|---:|---:|---:|---:|
| MobileNet 0.70 | 179/232 | 494 | 77.2% | 36.2% | 49.3% |
| MobileNet 0.80 | 175/232 | 367 | 75.4% | 47.7% | 58.4% |
| ResNet-50 0.70 | 191/232 | 804 | 82.3% | 23.8% | 36.9% |

The seven-seed extension reuses COCO128 images. Correct proposals among matched AI findings (140/143 at the stricter setting) exclude missed errors and unmatched suggestions. Keep human approval.

[Independent pedestrian experiment](antigravity/phase4_penn_results.json) recovered 115 of 130 removed pedestrian annotations on the held-out portion of Penn-Fudan. This tests one class only.

## Downstream pilot

[Metrics](antigravity/cloud_training/MODEL_COMPARISON.csv) · [Limitations](antigravity/cloud_training/LIMITATIONS.md) · [Notebook](antigravity/cloud_training/downstream_training_colab_v2.ipynb)

YOLOv8n validation mAP50-95 on 26 images, one seed. Simulated corrections vs corrupted training labels scored 0.4749 vs 0.4666 at best checkpoints and 0.2201 vs 0.2338 at final checkpoints. Training image counts differed (99 vs 112). This does not establish a reliable downstream improvement or evaluate the live review workflow.

## Reproduction notes

[Local scripts](antigravity/REPRODUCE.md) · [Cloud instructions](antigravity/cloud_training/REPRODUCE.md)

Copy this round2-local directory into a separate scratch parent beside a hashbang checkout at 47e5070. Replace DATALENS_ROOT with that parent and USER_HOME with your home directory. Supply datasets, model weights and caches separately. Local scripts expect the original experiment layout and may regenerate files, so use disposable copies. Use the v2 notebook above for the completed cloud pilot. Local feasibility records predate the cloud run. This archive was checked for syntax and data readability, with no training rerun during publication.
