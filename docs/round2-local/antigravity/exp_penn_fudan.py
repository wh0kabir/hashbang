"""Phase 4: Independent Dataset Validation on Penn-Fudan Pedestrian Dataset (170 images).

Evaluates DataLens (fasterrcnn_mobilenet_v3_large_fpn) on Penn.zip while keeping:
- Original 40-image subset (seed 137 from external.py) separate from
- Untouched 130-image held-out subset.

Re-uses round2-local/.cache/predictions (read-only) when present, and caches
new Penn-Fudan detections inside round2-local/antigravity/.cache/predictions/.
Never modifies hashbang/, datalens-ai/, or existing round2-local/ files.
"""
from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import random
import re
import statistics
import sys
import time
import zipfile
from pathlib import Path
from typing import Any

from PIL import Image

ANTIGRAVITY_DIR = Path(__file__).resolve().parent
LAB_DIR = ANTIGRAVITY_DIR.parent
ROOT_DIR = LAB_DIR.parent
REPO_DIR = ROOT_DIR / "hashbang"

sys.path.insert(0, str(REPO_DIR))
os.environ.setdefault("TORCH_HOME", str(LAB_DIR / "torch"))

import torch

torch.set_num_threads(4)

from ai_engine.detector import ObjectDetector, compute_file_sha256
from ai_engine.verify import VerifyConfig, _compare_image
from shared.schema import Annotation, BBox, ImageRecord, IssueType

logging.disable(logging.WARNING)

PENN_ZIP = LAB_DIR / "Penn.zip"
EXISTING_CACHE_DIR = LAB_DIR / ".cache" / "predictions"
NEW_CACHE_DIR = ANTIGRAVITY_DIR / ".cache" / "predictions"
IMAGE_EXTRACT_DIR = ANTIGRAVITY_DIR / ".cache" / "penn_images"
OUTPUT_JSON = ANTIGRAVITY_DIR / "phase4_penn_results.json"

MODEL_NAME = "fasterrcnn_mobilenet_v3_large_fpn"
CLASS_NAMES = ["person"]
CLASS_TO_ID = {"person": 0}


def parse_penn_boxes(raw_text: str, width: int, height: int) -> list[BBox]:
    """Parse Penn-Fudan annotation text into normalized BBox objects."""
    matches = re.findall(
        r"Ymax\)\s*:\s*\((\d+),\s*(\d+)\) - \((\d+),\s*(\d+)\)",
        raw_text,
    )
    boxes = [
        BBox(
            x1=(int(a) - 1) / width,
            y1=(int(b) - 1) / height,
            x2=int(c) / width,
            y2=int(d) / height,
        )
        for a, b, c, d in matches
    ]
    expected_match = re.search(r"ground truth\s*:\s*(\d+)", raw_text)
    assert expected_match is not None, "Missing ground truth count in annotation"
    expected_count = int(expected_match.group(1))
    assert len(boxes) == expected_count and len(boxes) > 0, (
        f"Box count mismatch: parsed {len(boxes)} vs expected {expected_count}"
    )
    return boxes


def perturb_box_for_iou(
    box: BBox,
    rng: random.Random,
    min_iou: float = 0.20,
    max_iou: float = 0.45,
) -> tuple[BBox, float]:
    """Create a deliberately misplaced box whose IoU with `box` is in [min_iou, max_iou]."""
    w = box.x2 - box.x1
    h = box.y2 - box.y1
    shifts = [0.40, 0.45, 0.50, 0.55, 0.35, 0.60, 0.65, 0.30, 0.70, 0.75]
    directions = [(1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, -1), (1, -1), (-1, 1)]
    rng.shuffle(directions)

    for s in shifts:
        for dx_dir, dy_dir in directions:
            dx = dx_dir * s * w
            dy = dy_dir * s * h
            nx1 = max(0.0, min(0.99, box.x1 + dx))
            ny1 = max(0.0, min(0.99, box.y1 + dy))
            nx2 = max(nx1 + 1e-4, min(1.0, box.x2 + dx))
            ny2 = max(ny1 + 1e-4, min(1.0, box.y2 + dy))
            cand = BBox(x1=nx1, y1=ny1, x2=nx2, y2=ny2)
            iou = cand.iou(box)
            if min_iou <= iou <= max_iou:
                return cand, iou

    # Fallback: scale + shift
    for scale in (0.65, 0.55, 1.45, 1.60):
        for s in (0.25, 0.35, 0.45, 0.55):
            for dx_dir, dy_dir in directions:
                cx = (box.x1 + box.x2) / 2 + dx_dir * s * w
                cy = (box.y1 + box.y2) / 2 + dy_dir * s * h
                nw = w * scale
                nh = h * scale
                nx1 = max(0.0, min(0.99, cx - nw / 2))
                ny1 = max(0.0, min(0.99, cy - nh / 2))
                nx2 = max(nx1 + 1e-4, min(1.0, cx + nw / 2))
                ny2 = max(ny1 + 1e-4, min(1.0, cy + nh / 2))
                cand = BBox(x1=nx1, y1=ny1, x2=nx2, y2=ny2)
                iou = cand.iou(box)
                if min_iou <= iou <= max_iou:
                    return cand, iou

    raise RuntimeError(f"Could not construct misplaced box with IoU in [{min_iou}, {max_iou}] for {box}")


def box_area(b: BBox) -> float:
    return max(0.0, b.x2 - b.x1) * max(0.0, b.y2 - b.y1)


def size_bucket(area: float) -> str:
    if area < 0.03:
        return "small (<0.03)"
    if area < 0.10:
        return "medium (0.03-0.10)"
    return "large (>=0.10)"


def overlap_bucket(max_other_iou: float) -> str:
    if max_other_iou == 0.0:
        return "isolated (IoU=0)"
    if max_other_iou < 0.20:
        return "low_overlap (0<IoU<0.2)"
    return "overlapping (IoU>=0.2)"


def summarize_times(times_sec: list[float]) -> dict[str, float]:
    if not times_sec:
        return {"count": 0, "total_sec": 0.0, "mean_ms": 0.0, "median_ms": 0.0, "p95_ms": 0.0, "min_ms": 0.0, "max_ms": 0.0}
    ms = sorted(t * 1000.0 for t in times_sec)
    p95_idx = min(len(ms) - 1, int(math.ceil(0.95 * len(ms)) - 1))
    return {
        "count": len(ms),
        "total_sec": round(sum(times_sec), 4),
        "mean_ms": round(statistics.mean(ms), 2),
        "median_ms": round(statistics.median(ms), 2),
        "p95_ms": round(ms[p95_idx], 2),
        "min_ms": round(ms[0], 2),
        "max_ms": round(ms[-1], 2),
    }


def detect_with_dual_cache(
    detector_readonly: ObjectDetector,
    detector_writable: ObjectDetector,
    img_path: Path,
) -> tuple[list[tuple[str, float, BBox]], str, float]:
    """Check round2-local/.cache/predictions first (read-only), else use antigravity/.cache/predictions."""
    t0 = time.perf_counter()
    sha = compute_file_sha256(img_path)
    ro_cache_file = detector_readonly._cache_path(sha)
    if ro_cache_file.exists():
        cached = detector_readonly._read_cache(ro_cache_file)
        if cached is not None:
            filtered = [(c, conf, b) for c, conf, b in cached if c == "person"]
            return filtered, "existing_round2_cache", time.perf_counter() - t0

    rw_cache_file = detector_writable._cache_path(sha)
    was_cached = rw_cache_file.exists()
    dets = detector_writable.detect(img_path, class_names=CLASS_NAMES)
    source = "antigravity_cache" if was_cached else "cold_inference"
    return dets, source, time.perf_counter() - t0


def evaluate_subset(records: list[dict[str, Any]], subset_name: str) -> dict[str, Any]:
    """Compute all Phase 4 metrics on a subset of Penn-Fudan records."""
    n_images = len(records)
    total_gt = sum(len(r["boxes"]) for r in records)

    # 1. Missing annotation recovery
    missing_eval: dict[str, Any] = {}
    for thresh in (0.7, 0.8):
        cfg = VerifyConfig(flag_threshold=thresh)
        recovered = 0
        recovered_ious: list[float] = []
        recovered_confs: list[float] = []
        missed_areas: list[float] = []
        missed_overlaps: list[float] = []

        for r in records:
            del_idx = r["deleted_idx"]
            del_box = r["boxes"][del_idx]
            anns = [
                Annotation(class_id=0, class_name="person", bbox=b)
                for k, b in enumerate(r["boxes"])
                if k != del_idx
            ]
            img_rec = ImageRecord(
                image_id=r["image"], path=r["image"], width=r["width"], height=r["height"], annotations=anns
            )
            flags = _compare_image(img_rec, r["detections"], CLASS_TO_ID, cfg)
            missing_flags = [f for f in flags if f.type == IssueType.MISSING_ANNOTATION]
            matches = [(f.confidence, f.bbox.iou(del_box)) for f in missing_flags if f.bbox.iou(del_box) >= 0.5]
            if matches:
                recovered += 1
                best_conf, best_iou = max(matches, key=lambda x: x[1])
                recovered_ious.append(best_iou)
                recovered_confs.append(best_conf)
            else:
                missed_areas.append(box_area(del_box))
                missed_overlaps.append(r["target_max_other_iou"])

        missing_eval[f"thresh_{thresh:.1f}"] = {
            "recovered": recovered,
            "total": n_images,
            "recall": round(recovered / n_images, 4) if n_images else 0.0,
            "mean_matched_iou": round(statistics.mean(recovered_ious), 4) if recovered_ious else 0.0,
            "mean_matched_conf": round(statistics.mean(recovered_confs), 4) if recovered_confs else 0.0,
            "missed_count": n_images - recovered,
            "missed_mean_area": round(statistics.mean(missed_areas), 4) if missed_areas else 0.0,
            "missed_mean_overlap_iou": round(statistics.mean(missed_overlaps), 4) if missed_overlaps else 0.0,
        }

    # 2. Deliberately misplaced boxes (IoU 0.20 - 0.45)
    misplaced_eval: dict[str, Any] = {}
    perturbed_ious = [r["perturbed_iou"] for r in records]
    for thresh in (0.7, 0.8, 0.85):
        cfg = VerifyConfig(flag_threshold=thresh)
        flagged_bad_box = 0
        correct_suggestion = 0
        flagged_as_missing_instead = 0
        suggested_ious: list[float] = []

        for r in records:
            t_idx = r["deleted_idx"]
            orig_box = r["boxes"][t_idx]
            pert_box = r["perturbed_box"]
            anns = [
                Annotation(class_id=0, class_name="person", bbox=(pert_box if k == t_idx else b))
                for k, b in enumerate(r["boxes"])
            ]
            img_rec = ImageRecord(
                image_id=r["image"], path=r["image"], width=r["width"], height=r["height"], annotations=anns
            )
            flags = _compare_image(img_rec, r["detections"], CLASS_TO_ID, cfg)
            bad_flags = [
                f for f in flags
                if f.type == IssueType.BAD_BOX_POSITION and f.bbox.iou(pert_box) >= 0.99
            ]
            if bad_flags:
                flagged_bad_box += 1
                s_iou = bad_flags[0].suggested_bbox.iou(orig_box) if bad_flags[0].suggested_bbox else 0.0
                suggested_ious.append(s_iou)
                if s_iou >= 0.5:
                    correct_suggestion += 1
            else:
                # Check if it was flagged as missing_annotation near the original box instead
                miss_near = [
                    f for f in flags
                    if f.type == IssueType.MISSING_ANNOTATION and f.bbox.iou(orig_box) >= 0.5
                ]
                if miss_near:
                    flagged_as_missing_instead += 1

        misplaced_eval[f"thresh_{thresh:.2f}"] = {
            "flagged_bad_box_position": flagged_bad_box,
            "total": n_images,
            "recall": round(flagged_bad_box / n_images, 4) if n_images else 0.0,
            "correct_suggestions_iou_ge_05": correct_suggestion,
            "correction_accuracy_among_flagged": round(correct_suggestion / flagged_bad_box, 4) if flagged_bad_box else 0.0,
            "end_to_end_correction_rate": round(correct_suggestion / n_images, 4) if n_images else 0.0,
            "mean_suggested_iou_to_orig": round(statistics.mean(suggested_ious), 4) if suggested_ious else 0.0,
            "flagged_as_missing_instead": flagged_as_missing_instead,
        }

    # 3. Additional missing-label flags & bad_box flags on intact images
    intact_eval: dict[str, Any] = {}
    gt_areas = [box_area(b) for r in records for b in r["boxes"]]
    for thresh in (0.7, 0.8):
        cfg = VerifyConfig(flag_threshold=thresh)
        extra_missing_count = 0
        images_with_extra_missing = 0
        extra_bad_box_count = 0
        extra_confs: list[float] = []
        extra_areas: list[float] = []

        for r in records:
            anns = [Annotation(class_id=0, class_name="person", bbox=b) for b in r["boxes"]]
            img_rec = ImageRecord(
                image_id=r["image"], path=r["image"], width=r["width"], height=r["height"], annotations=anns
            )
            flags = _compare_image(img_rec, r["detections"], CLASS_TO_ID, cfg)
            m_flags = [f for f in flags if f.type == IssueType.MISSING_ANNOTATION]
            b_flags = [f for f in flags if f.type == IssueType.BAD_BOX_POSITION]
            if m_flags:
                images_with_extra_missing += 1
            extra_missing_count += len(m_flags)
            extra_bad_box_count += len(b_flags)
            for f in m_flags:
                extra_confs.append(f.confidence)
                extra_areas.append(box_area(f.bbox))

        intact_eval[f"thresh_{thresh:.1f}"] = {
            "extra_missing_flags": extra_missing_count,
            "images_with_extra_missing": images_with_extra_missing,
            "pct_images_with_extra_missing": round(images_with_extra_missing / n_images, 4) if n_images else 0.0,
            "extra_bad_box_flags": extra_bad_box_count,
            "extra_missing_mean_conf": round(statistics.mean(extra_confs), 4) if extra_confs else 0.0,
            "extra_missing_median_conf": round(statistics.median(extra_confs), 4) if extra_confs else 0.0,
            "extra_missing_ge_090": sum(1 for c in extra_confs if c >= 0.90),
            "extra_missing_mean_area": round(statistics.mean(extra_areas), 4) if extra_areas else 0.0,
            "extra_missing_median_area": round(statistics.median(extra_areas), 4) if extra_areas else 0.0,
            "gt_mean_area": round(statistics.mean(gt_areas), 4) if gt_areas else 0.0,
            "gt_median_area": round(statistics.median(gt_areas), 4) if gt_areas else 0.0,
        }

    # 4. Small / overlapping pedestrian stratification (both target-level and all-GT-level at thresh=0.7)
    size_strata_target: dict[str, dict[str, int]] = {}
    overlap_strata_target: dict[str, dict[str, int]] = {}
    size_strata_all_gt: dict[str, dict[str, int]] = {}
    overlap_strata_all_gt: dict[str, dict[str, int]] = {}

    cfg07 = VerifyConfig(flag_threshold=0.7)
    for r in records:
        del_idx = r["deleted_idx"]
        del_box = r["boxes"][del_idx]
        sb = size_bucket(box_area(del_box))
        ob = overlap_bucket(r["target_max_other_iou"])
        for d, key in ((size_strata_target, sb), (overlap_strata_target, ob)):
            if key not in d:
                d[key] = {"total": 0, "missing_recovered_07": 0, "misplaced_flagged_07": 0}
            d[key]["total"] += 1

        # Missing recovery check
        anns_miss = [
            Annotation(class_id=0, class_name="person", bbox=b)
            for k, b in enumerate(r["boxes"])
            if k != del_idx
        ]
        flags_miss = _compare_image(
            ImageRecord(image_id=r["image"], path=r["image"], width=r["width"], height=r["height"], annotations=anns_miss),
            r["detections"],
            CLASS_TO_ID,
            cfg07,
        )
        if any(f.type == IssueType.MISSING_ANNOTATION and f.bbox.iou(del_box) >= 0.5 for f in flags_miss):
            size_strata_target[sb]["missing_recovered_07"] += 1
            overlap_strata_target[ob]["missing_recovered_07"] += 1

        # Misplaced box check
        pert_box = r["perturbed_box"]
        anns_pert = [
            Annotation(class_id=0, class_name="person", bbox=(pert_box if k == del_idx else b))
            for k, b in enumerate(r["boxes"])
        ]
        flags_pert = _compare_image(
            ImageRecord(image_id=r["image"], path=r["image"], width=r["width"], height=r["height"], annotations=anns_pert),
            r["detections"],
            CLASS_TO_ID,
            cfg07,
        )
        if any(f.type == IssueType.BAD_BOX_POSITION and f.bbox.iou(pert_box) >= 0.99 for f in flags_pert):
            size_strata_target[sb]["misplaced_flagged_07"] += 1
            overlap_strata_target[ob]["misplaced_flagged_07"] += 1

        # All-GT detection recall (person det conf >= 0.7, IoU >= 0.5)
        conf_dets = [b for cls_name, conf, b in r["detections"] if cls_name == "person" and conf >= 0.7]
        for k, gt_b in enumerate(r["boxes"]):
            max_other = max((gt_b.iou(other) for j, other in enumerate(r["boxes"]) if j != k), default=0.0)
            gsb = size_bucket(box_area(gt_b))
            gob = overlap_bucket(max_other)
            for d, key in ((size_strata_all_gt, gsb), (overlap_strata_all_gt, gob)):
                if key not in d:
                    d[key] = {"total_gt": 0, "matched_iou_ge_05": 0}
                d[key]["total_gt"] += 1
            if any(gt_b.iou(db) >= 0.5 for db in conf_dets):
                size_strata_all_gt[gsb]["matched_iou_ge_05"] += 1
                overlap_strata_all_gt[gob]["matched_iou_ge_05"] += 1

    for d in (size_strata_target, overlap_strata_target):
        for v in d.values():
            v["missing_recall_07"] = round(v["missing_recovered_07"] / v["total"], 4) if v["total"] else 0.0
            v["misplaced_recall_07"] = round(v["misplaced_flagged_07"] / v["total"], 4) if v["total"] else 0.0

    for d in (size_strata_all_gt, overlap_strata_all_gt):
        for v in d.values():
            v["detector_recall_07"] = round(v["matched_iou_ge_05"] / v["total_gt"], 4) if v["total_gt"] else 0.0

    return {
        "subset": subset_name,
        "images": n_images,
        "total_gt_pedestrians": total_gt,
        "avg_pedestrians_per_image": round(total_gt / n_images, 2) if n_images else 0.0,
        "perturbed_iou_stats": {
            "min": round(min(perturbed_ious), 4),
            "max": round(max(perturbed_ious), 4),
            "mean": round(statistics.mean(perturbed_ious), 4),
        },
        "missing_annotation_eval": missing_eval,
        "misplaced_box_eval": misplaced_eval,
        "intact_image_flags": intact_eval,
        "stratification": {
            "target_by_size": size_strata_target,
            "target_by_overlap": overlap_strata_target,
            "all_gt_by_size": size_strata_all_gt,
            "all_gt_by_overlap": overlap_strata_all_gt,
        },
    }


def main() -> None:
    assert PENN_ZIP.exists(), f"Missing {PENN_ZIP}"
    IMAGE_EXTRACT_DIR.mkdir(parents=True, exist_ok=True)
    NEW_CACHE_DIR.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(PENN_ZIP) as z:
        assert z.testzip() is None, "Penn.zip failed integrity check"
        all_ann_files = sorted(
            n for n in z.namelist() if "/Annotation/" in n and n.endswith(".txt")
        )
        assert len(all_ann_files) == 170, f"Expected 170 annotations, got {len(all_ann_files)}"

        # Exact seed 137 subset from external.py
        rng_137 = random.Random(137)
        sample_40_files = rng_137.sample(all_ann_files, 40)
        sample_40_set = set(sample_40_files)
        heldout_130_files = [f for f in all_ann_files if f not in sample_40_set]

        detector_ro = ObjectDetector(model_name=MODEL_NAME, cache_dir=EXISTING_CACHE_DIR)
        detector_rw = ObjectDetector(model_name=MODEL_NAME, cache_dir=NEW_CACHE_DIR)

        # Measure cold model load time once
        t_load_start = time.perf_counter()
        detector_rw._ensure_model()
        model_load_sec = time.perf_counter() - t_load_start

        rng_pert = random.Random(4242)
        rng_heldout = random.Random(2026)

        records_40: list[dict[str, Any]] = []
        records_130: list[dict[str, Any]] = []
        cold_times_130: list[float] = []
        existing_cache_times: list[float] = []

        # Process seed-137 40-image subset in exact external.py order
        for idx, ann_name in enumerate(sample_40_files, 1):
            raw = z.read(ann_name).decode("latin1")
            png_basename = ann_name.split("/")[-1][:-4] + ".png"
            img_path = IMAGE_EXTRACT_DIR / png_basename
            if not img_path.exists():
                img_path.write_bytes(z.read(f"PennFudanPed/PNGImages/{png_basename}"))
            with Image.open(img_path) as im:
                w, h = im.size
            boxes = parse_penn_boxes(raw, w, h)
            deleted_idx = rng_137.randrange(len(boxes))
            pert_box, pert_iou = perturb_box_for_iou(boxes[deleted_idx], rng_pert)
            max_other_iou = max(
                (boxes[deleted_idx].iou(other) for k, other in enumerate(boxes) if k != deleted_idx),
                default=0.0,
            )
            dets, cache_src, elapsed = detect_with_dual_cache(detector_ro, detector_rw, img_path)
            if cache_src == "existing_round2_cache":
                existing_cache_times.append(elapsed)

            records_40.append({
                "image": png_basename,
                "width": w,
                "height": h,
                "boxes": boxes,
                "deleted_idx": deleted_idx,
                "perturbed_box": pert_box,
                "perturbed_iou": pert_iou,
                "target_max_other_iou": max_other_iou,
                "detections": dets,
                "cache_source": cache_src,
            })

        # Process untouched 130-image held-out subset
        for idx, ann_name in enumerate(heldout_130_files, 1):
            raw = z.read(ann_name).decode("latin1")
            png_basename = ann_name.split("/")[-1][:-4] + ".png"
            img_path = IMAGE_EXTRACT_DIR / png_basename
            if not img_path.exists():
                img_path.write_bytes(z.read(f"PennFudanPed/PNGImages/{png_basename}"))
            with Image.open(img_path) as im:
                w, h = im.size
            boxes = parse_penn_boxes(raw, w, h)
            deleted_idx = rng_heldout.randrange(len(boxes))
            pert_box, pert_iou = perturb_box_for_iou(boxes[deleted_idx], rng_pert)
            max_other_iou = max(
                (boxes[deleted_idx].iou(other) for k, other in enumerate(boxes) if k != deleted_idx),
                default=0.0,
            )
            dets, cache_src, elapsed = detect_with_dual_cache(detector_ro, detector_rw, img_path)
            if cache_src == "cold_inference":
                cold_times_130.append(elapsed)

            records_130.append({
                "image": png_basename,
                "width": w,
                "height": h,
                "boxes": boxes,
                "deleted_idx": deleted_idx,
                "perturbed_box": pert_box,
                "perturbed_iou": pert_iou,
                "target_max_other_iou": max_other_iou,
                "detections": dets,
                "cache_source": cache_src,
            })
            if idx % 25 == 0:
                print(f"Held-out progress: {idx}/130 ({cache_src})", flush=True)

    # Measure warm cached read time across all 170 images
    warm_cache_times: list[float] = []
    for r in records_40 + records_130:
        img_path = IMAGE_EXTRACT_DIR / r["image"]
        _, _, elapsed = detect_with_dual_cache(detector_ro, detector_rw, img_path)
        warm_cache_times.append(elapsed)

    eval_40 = evaluate_subset(records_40, "seed137_40")
    eval_130 = evaluate_subset(records_130, "heldout_130")
    eval_170 = evaluate_subset(records_40 + records_130, "combined_170")

    payload = {
        "experiment": "phase4_penn_fudan_independent_validation",
        "model_name": MODEL_NAME,
        "dataset": "Penn-Fudan Pedestrian (Penn.zip)",
        "total_images": 170,
        "dataset_scope_limitation": (
            "Penn-Fudan is a pedestrian-only ('person') dataset; it validates person detection, "
            "missing-label recovery, and misplaced-box localization, and does NOT validate the "
            "other 79 COCO object classes."
        ),
        "cache_policy": {
            "existing_round2_cache_reused": sum(1 for r in records_40 if r["cache_source"] == "existing_round2_cache"),
            "new_antigravity_cache_entries": len(list(NEW_CACHE_DIR.glob("*.json"))),
        },
        "inference_timing": {
            "device": detector_rw.device,
            "torch_num_threads": torch.get_num_threads(),
            "model_load_sec": round(model_load_sec, 4),
            "heldout_130_cold_inference": summarize_times(cold_times_130),
            "all_170_warm_cached_lookup": summarize_times(warm_cache_times),
        },
        "subsets": {
            "seed137_40": eval_40,
            "heldout_130": eval_130,
            "combined_170": eval_170,
        },
    }

    OUTPUT_JSON.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"Wrote {OUTPUT_JSON}", flush=True)
    print("Seed-137 (40):", json.dumps(eval_40["missing_annotation_eval"], indent=2))
    print("Held-out (130):", json.dumps(eval_130["missing_annotation_eval"], indent=2))
    print("Held-out misplaced (130):", json.dumps(eval_130["misplaced_box_eval"], indent=2))


if __name__ == "__main__":
    main()
