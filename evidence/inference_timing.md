# AI Inference Timing & Evidence Summary (AI-Only)

- **Timestamp (UTC):** `2026-12-09T16:57:24.953469+00:00`
- **Dataset:** `coco128` (128 images)
- **Model:** `fasterrcnn_mobilenet_v3_large_fpn` (`COCO_V1`, device `cpu`)
- **Flag threshold:** `0.7` (store threshold `0.3`)

## Measured Timing
- **5-image cold inference (including model load):** `5.7588s` (1.1518s/img)
  - `000000000009.jpg`: 7 detections in `1.619s`
  - `000000000025.jpg`: 2 detections in `1.1151s`
  - `000000000030.jpg`: 3 detections in `1.0371s`
  - `000000000034.jpg`: 1 detections in `0.9835s`
  - `000000000036.jpg`: 2 detections in `1.004s`
- **5-image cached retrieval:** `0.0102s` (0.00204s/img)
- **Full 128-image AI verification (cached predictions):** `0.1961s` (`0.0015s/img`)

## Verification Output
- **Images attempted / processed / skipped:** `128` / `128` / `0`
- **Total predictions stored (>= 0.3):** `1162`
- **Total suspected AI issues:** `78` (`{'missing_annotation': 42, 'bad_box_position': 27, 'wrong_class': 9}`)

## Note
This is AI-only evidence generated without `backend.rules` or `backend.pipeline` (which remain unimplemented placeholders from Role B).
