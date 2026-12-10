# Benchmarks

1. `inject_errors.py` (owner B) copies `datasets/coco128` to `datasets/coco128_injected` with a fixed seed and writes `ground_truth.json`.
2. Audit it: `python -m backend.pipeline datasets/coco128_injected --out runs/injected`
3. `evaluate.py` (owner C) compares `runs/injected/audit_report.json` with `ground_truth.json` -> `results.json`, `results.md`, chart PNG.

`ground_truth.json` format - list of:
```json
{"image_id": "images/train2017/xxx.jpg", "type": "missing_annotation", "detail": "removed box 2 (class person)", "box": [x1, y1, x2, y2]}
```
Optional extra keys: `related_image_id` (duplicate types: the original image), `original_box` (bad_box_position: the box before it was moved).
`type` uses the same values as `shared.schema.IssueType`. `box` is the normalised xyxy box affected (omit for image-level errors). For duplicate types, `image_id` is the NEW copy and `detail` names the original; a hit is a duplicate issue on either image of the pair.
