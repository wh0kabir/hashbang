# DataLens AI — AI Engine & Evaluation Module (`ai_engine/`, `benchmarks/evaluate.py`)

## 1. Overview
The AI engine provides an automated, pretrained **second opinion** for YOLO-format object-detection datasets. It does **not** train a new model in Round 1 and never marks findings as "confirmed errors"; every finding is a **suspected annotation issue** ranked by priority for human review.

Owned files:
- `ai_engine/detector.py` — Pretrained object detector wrapper and persistent prediction cache.
- `ai_engine/verify.py` — Annotation-vs-prediction comparison rules and priority scoring.
- `benchmarks/evaluate.py` — Deterministic planted-error evaluation, threshold sweep, and reporting.
- `tests/test_ai_detector.py`, `tests/test_ai_verify.py`, `tests/test_ai_evaluate.py` — Deterministic unit tests.

---

## 2. CPU Installation & Tested Environment
Tested on Python `3.12.10` (Windows AMD64, CPU-only). Pinned tested versions are recorded in `evidence/requirements-tested.txt` (shared `requirements.txt` is unchanged).

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate  (Linux/macOS: source .venv/bin/activate)
pip install -r requirements.txt
# Optional explicit CPU-only PyTorch wheels if needed:
# pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
```

---

## 3. Model Selection & Inference (`ai_engine/detector.py`)
- **Default model:** `torchvision.models.detection.fasterrcnn_mobilenet_v3_large_fpn` with `FasterRCNN_MobileNet_V3_Large_FPN_Weights.DEFAULT` (`COCO_V1`). Chosen because it is ~75 MB, free, open-source, and runs at ~1.0s/image on CPU without requiring a GPU.
- **Optional alternative:** `fasterrcnn_resnet50_fpn` (`FasterRCNN_ResNet50_FPN_Weights.DEFAULT`) is supported via `model_name="fasterrcnn_resnet50_fpn"` for higher accuracy when compute allows.
- **Device selection:** `select_device()` automatically picks `cuda`, then `mps`, then `cpu`.
- **Execution hygiene:** The model is loaded **once per `ObjectDetector` instance**, set to `model.eval()`, and executed inside `torch.inference_mode()`. Input images are opened with Pillow and converted to RGB.

---

## 3. Class Mapping
TorchVision COCO models use 91-class numeric indices with `"N/A"` and `"__background__"` entries, whereas YOLO/COCO128 datasets use contiguous 0-based indices (`0..79`).

`map_coco_label()` resolves TorchVision numeric `label_id`s using `weights.meta["categories"][label_id]`, ignores `"N/A"` / `"__background__"`, and matches strictly **by class name** (e.g., `"bowl"` -> `"bowl"`) into `DatasetInfo.class_names`. Any detector class not present in the dataset's `class_names` is ignored.

---

## 4. Bounding Box Conventions & IoU
All bounding boxes in `shared/schema.py` (`BBox`) use **normalized `xyxy` coordinates** (`x1, y1, x2, y2` in `[0.0, 1.0]`, origin top-left).
- `normalize_xyxy_box()` converts pixel predictions from Faster R-CNN into `[0, 1]` `BBox` instances and filters zero/negative-area boxes.
- `BBox.iou(other)` computes Intersection over Union (`intersection_area / union_area`, returning `0.0` when union is `0`).

---

## 5. Verification Rules (`ai_engine/verify.py`)
`verify_images(root, images, class_names, *, flag_threshold=0.7, progress=None)` populates `image.predictions` with all detections `>= store_threshold` (default `0.3`) so the UI can render them, then compares confident detections (`>= flag_threshold`, default `0.7`) against **valid** human annotations (`ann.bbox.is_valid()`).

Configurable thresholds live in `VerifyConfig`:
- `flag_threshold = 0.7`
- `iou_match = 0.5`
- `iou_loose = 0.1`
- `store_threshold = 0.3`

Three checks are applied (with duplicate suppression and corrupt-image resilience):
1. **`MISSING_ANNOTATION`**: A confident detection (`>= 0.7`) has `best_iou < 0.1` against **all** valid annotations of **any** class. (`class_name` = detected class, `bbox` = detected box).
2. **`WRONG_CLASS`**: A confident detection has `best_iou >= 0.5` with a valid annotation of a **different** class, and no same-class annotation already matches that object at `IoU >= 0.5`. (`class_name` = human label, `suggested_class` = detected class, `bbox` = human label box).
3. **`BAD_BOX_POSITION`**: A valid annotation not matched at `IoU >= 0.5` has a nearby same-class confident detection with `0.1 <= IoU < 0.5` and no better-matching annotation. (`class_name` = human label, `bbox` = human label box, `suggested_bbox` = detected box).

---

## 6. Priority Scoring & Severity
Every AI issue is assigned:
$$\text{priority\_score} = \text{confidence} \times \text{weight}$$
- `MISSING_ANNOTATION`: weight `1.0`
- `WRONG_CLASS`: weight `0.9`
- `BAD_BOX_POSITION`: weight `0.6`

Severity thresholds:
- `HIGH`: `priority_score >= 0.8`
- `MEDIUM`: `0.55 <= priority_score < 0.8`
- `LOW`: `priority_score < 0.55`

---

## 7. Prediction Caching
`ObjectDetector` caches raw detections (`>= store_threshold = 0.3`) as JSON under `.cache/predictions/` keyed by SHA-256 of:
`(image_sha256, model_name, weights_name, store_threshold)`.
- Cache writes use temporary files + `os.replace()` for atomic persistence.
- Cache reads validate metadata (`model_name`, `weights_name`, `store_threshold`), finite confidence in `[0, 1]`, finite valid `BBox` coordinates (`is_valid()`), and legitimate model categories. Invalid cache entries trigger safe regeneration for that image only.
- Corrupt/unreadable images raise `CorruptImageError` (logged and skipped by `verify_images`), while systemic model/PyTorch errors (`RuntimeError`, etc.) propagate immediately with diagnostic context.
- Caching at `0.3` independently of `flag_threshold` allows instant threshold sweeps (`0.5, 0.6, 0.7, 0.8`) without re-running model inference.

---

## 8. Measured Performance (COCO128 on CPU)
Measured on AMD Ryzen 7 7730U (CPU-only, `torch 2.15.0+cpu`, `torchvision 0.29.2+cpu`):
- **5-image cold vs. cached test:**
  - Cold total (including first-run model download/load): `14.879s` (`2.976s/image`; `~0.96s/image` after model load).
  - Cached total: `0.0825s` (`0.01651s/image`).
- **Full COCO128 run (128 images, `flag_threshold=0.7`):**
  - `seconds_per_image`: `1.0897s`
  - Predictions stored (`>= 0.3`): `1162`
  - Suspected AI issues flagged: `78` (`missing_annotation`: 42, `bad_box_position`: 27, `wrong_class`: 9)

---

## 9. Benchmark Methodology (`benchmarks/evaluate.py`) & Limitations
- **Matching:** Deterministic maximum-cardinality one-to-one bipartite matching (Kuhn's algorithm with deterministic priority/IoU tie-breaking) requiring identical `type` and `image_id` (plus `IoU >= 0.3` for box issues, and exact normalized pair matching for duplicates — or fallback match on either image when a side omits the partner — never unrestricted substring matching).
- **Precision caveat:** Precision against injected errors is a **lower bound**, because COCO128 contains natural annotation mistakes; unmatched flags are not automatically false positives.
- **COCO overlap caveat:** Because the detector is pretrained on COCO and COCO128 is derived from COCO, recall on COCO128 is optimistic compared to an unseen domain.
- **Round 2 roadmap:** Evaluate on an unseen dataset, support COCO JSON format, offer one-click human-approved box/class fixes, and measure downstream model training accuracy before vs. after dataset cleaning.

---

## 10. Jury Questions & Answers (15 Q&As)

1. **Why use a pretrained detector instead of training your own model?**
   We have zero training budget and a 28-hour hackathon timeline. A pretrained Faster R-CNN acts as an objective second opinion; a human reviewer still makes the final Approve/Reject call.
2. **Why `fasterrcnn_mobilenet_v3_large_fpn` as the default?**
   It is lightweight (~75 MB), runs in ~1.0s/image on a standard laptop CPU, and requires no GPU, while `fasterrcnn_resnet50_fpn` remains available as an option.
3. **Why not map COCO class IDs numerically from TorchVision to YOLO?**
   TorchVision uses 91-class COCO indices with `"N/A"` gaps, while YOLO uses contiguous 0-79 indices. Mapping by numeric ID would silently corrupt labels, so we map strictly by class name via `weights.meta["categories"]`.
4. **What happens if the detector sees a class not in the dataset's `data.yaml`?**
   `map_coco_label()` / `verify_images()` ignores it so out-of-vocabulary detections never create false missing-annotation flags.
5. **Why store predictions down to `0.3` confidence if `flag_threshold` is `0.7`?**
   Storing `>= 0.3` lets the UI display lower-confidence context boxes and lets `evaluate.py` sweep thresholds (`0.5, 0.6, 0.7, 0.8`) directly from the disk cache.
6. **How do you distinguish `MISSING_ANNOTATION`, `WRONG_CLASS`, and `BAD_BOX_POSITION`?**
   If a confident detection (`>= 0.7`) has `IoU < 0.1` with all valid labels, it's `MISSING_ANNOTATION`. If `IoU >= 0.5` with a different-class label (and no same-class match), it's `WRONG_CLASS`. If `0.1 <= IoU < 0.5` with a same-class label (and no better match), it's `BAD_BOX_POSITION`.
7. **Why use IoU thresholds `0.5` and `0.1`?**
   `0.5` is the standard object-detection match threshold (same object); `0.1` separates "completely separate object" from "partially overlapping/misplaced box". Both live in `VerifyConfig` for tuning.
8. **How do you prevent duplicate AI issues when two detections overlap the same object?**
   We sort confident detections by descending confidence, match strong same-class pairs first, mark matched annotations/detections as consumed, and suppress overlapping same-class `MISSING_ANNOTATION` flags (`IoU >= 0.5`).
9. **How do you handle invalid annotation boxes in the input?**
   `verify_images` filters annotations with `ann.bbox.is_valid()` so out-of-bounds or zero-area boxes are never treated as valid ground truth.
10. **What happens if an image file is corrupt or unreadable?**
    `verify_images` skips images with `width is None`/`height is None` and catches image-decoding exceptions so a single bad file never crashes the audit.
11. **How does priority scoring rank the review queue?**
    `priority_score = confidence * weight` (`1.0` missing, `0.9` wrong class, `0.6` bad box). Missing objects and wrong classes hurt downstream training more than slightly shifted boxes, so they rank higher.
12. **How does prediction caching avoid stale results?**
    Cache keys hash the image's raw SHA-256 bytes together with `model_name`, `weights_name`, and `store_threshold`. Modifying an image or switching models automatically misses the old cache.
13. **Why do you call precision "precision against injected errors (lower bound)"?**
    Because real datasets like COCO128 already contain unlabelled objects and natural mistakes. When our detector flags one of those, it isn't in `ground_truth.json`, which lowers apparent precision even if the flag is genuinely useful.
14. **What is the biggest limitation of benchmarking on COCO128?**
    The pretrained detector was trained on COCO, and COCO128 is a subset of COCO, so recall on COCO128 is optimistic. We state this openly and plan unseen-domain validation for Round 2.
15. **What have you NOT proven yet in Round 1?**
    We have not yet run a before-vs-after training experiment proving that fixing the flagged labels improves a downstream detector's mAP. That is our Round 2 experiment.
