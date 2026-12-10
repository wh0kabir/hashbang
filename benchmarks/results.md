# DataLens AI — Benchmark Evaluation Results

## Overall Summary

- **Injected errors:** 58
- **Matched planted errors (TP):** 43
- **Total flagged issues:** 126 (unmatched flags: 83)
- **Missed planted errors (FN):** 15
- **Recall (on this injected benchmark):** 74.1%
- **Precision against injected errors (lower bound):** 34.1%
- **F1 score (on this injected benchmark):** 46.7%

## Timing Breakdown

- **Total audit processing time (end-to-end pipeline):** 24.10s (0.1721s/image)
- **AI verification time per processed image:** 0.0576s/image

## Per-Type Breakdown

| Issue Type | Injected | Detected | Matched | Unmatched Flags | Missed | Precision (Lower Bound) | Recall | F1 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `bad_box_position` | 12 | 32 | 9 | 23 | 3 | 28.1% | 75.0% | 40.9% |
| `corrupt_image` | 4 | 4 | 4 | 0 | 0 | 100.0% | 100.0% | 100.0% |
| `duplicate_image` | 6 | 6 | 6 | 0 | 0 | 100.0% | 100.0% | 100.0% |
| `empty_label` | 0 | 4 | 0 | 4 | 0 | 0.0% | 0.0% | 0.0% |
| `invalid_annotation` | 6 | 9 | 6 | 3 | 0 | 66.7% | 100.0% | 80.0% |
| `missing_annotation` | 12 | 48 | 3 | 45 | 9 | 6.2% | 25.0% | 10.0% |
| `near_duplicate_image` | 6 | 6 | 6 | 0 | 0 | 100.0% | 100.0% | 100.0% |
| `wrong_class` | 12 | 17 | 9 | 8 | 3 | 52.9% | 75.0% | 62.1% |

## Confidence Threshold Sweep

| `flag_threshold` | Injected | Detected | Matched | Precision (Lower Bound) | Recall | F1 | Threshold Verification (s) |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 0.5 | 58 | 215 | 43 | 20.0% | 74.1% | 31.5% | 0.445 |
| 0.6 | 58 | 172 | 43 | 25.0% | 74.1% | 37.4% | 0.364 |
| 0.7 | 58 | 126 | 43 | 34.1% | 74.1% | 46.7% | 0.331 |
| 0.8 | 58 | 98 | 40 | 40.8% | 69.0% | 51.3% | 0.323 |

*Note: Any default threshold selected from this table is tuned on this injected benchmark, not independently validated on a held-out dataset.*

## Methodology & Honest Limitations

- **Matching rule:** Deterministic maximum-cardinality one-to-one bipartite matching requiring identical `type` and `image_id` (for box issues, IoU >= 0.30; for duplicate issues, exact normalized pair matching when both sides report the pair, or fallback match on either image when a side omits the partner).
- **Precision caveat:** Precision against injected errors is a **lower bound**, not an independently verified real-world precision. COCO128 contains natural annotation mistakes, so unmatched flags are not automatically false positives.
- **COCO128 overlap caveat:** The detector (`fasterrcnn_mobilenet_v3_large_fpn`) is pretrained on COCO, and COCO128 is derived from COCO. Recall and F1 here reflect this injected COCO128 benchmark only and must not be claimed as unseen-data performance.
- **Round 1 scope:** We have not yet demonstrated that training a downstream model on corrected datasets improves model accuracy (planned for Round 2).
