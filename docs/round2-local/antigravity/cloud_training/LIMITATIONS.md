# Limitations — Downstream Training Experiment

1. **Small Dataset Size (`coco128`):** Only `102` training images and `26` untouched validation images (`190` boxes across `43` classes). Many classes have only `1–2` validation instances, causing high metric variance (even Clean Reference `Model C` scored `0.6264` `mAP@0.5` vs Corrupted `Model A`'s `0.6312`).
2. **COCO Pretraining Overlap:** Both `yolov8n.pt` (downstream model) and `fasterrcnn_mobilenet_v3_large_fpn` (DataLens detector) are pretrained on COCO, so `25` epochs on `coco128` starts near convergence and is not representative of an unseen domain.
3. **Single Seed (`42`):** Due to free Colab session time limits, only seed `42` was executed (`25` epochs per arm).
4. **Simulator vs. Production:** Arm B used `[EXPERIMENTAL SIMULATOR]` (auto-accepting `conf >= 0.80` without human review), which altered intact COCO labels (`exact_label_file_matches_with_ref` dropped from `67` to `14`). Production DataLens requires human Approve/Reject decisions.
5. **Best vs. Last Checkpoint Divergence:** `best.pt` (`mAP@0.5 ~0.63`) vs `last.pt` (`mAP@0.5 ~0.35–0.37`) reflects `YOLOv8n` validation fluctuation on `26` images over `25` epochs with `patience=0`.
