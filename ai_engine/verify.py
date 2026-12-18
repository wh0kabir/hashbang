"""AI annotation verification (owner: C).

Uses a pretrained torchvision detector. No training. Predictions are
SUSPECTED issues for a human to review, never confirmed errors.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional

from PIL import UnidentifiedImageError

from ai_engine.detector import DEFAULT_MODEL_NAME, CorruptImageError, ObjectDetector
from backend.rules import EDGE_TOLERANCE
from shared.schema import (
    BBox,
    ImageRecord,
    Issue,
    IssueType,
    ModelInfo,
    Prediction,
    Severity,
    Source,
)

logger = logging.getLogger(__name__)

ProgressFn = Callable[[float, str], None]

_ISSUE_WEIGHTS: dict[IssueType, float] = {
    IssueType.MISSING_ANNOTATION: 1.0,
    IssueType.WRONG_CLASS: 0.9,
    IssueType.BAD_BOX_POSITION: 0.6,
}


@dataclass
class VerifyConfig:
    """Configurable thresholds for AI annotation verification."""

    flag_threshold: float = 0.7
    iou_match: float = 0.5
    iou_loose: float = 0.1
    store_threshold: float = 0.3
    model_name: str = DEFAULT_MODEL_NAME


def _priority_and_severity(confidence: float, issue_type: IssueType) -> tuple[float, Severity]:
    weight = _ISSUE_WEIGHTS[issue_type]
    priority = round(max(0.0, min(1.0, confidence * weight)), 4)
    if priority >= 0.8:
        severity = Severity.HIGH
    elif priority >= 0.55:
        severity = Severity.MEDIUM
    else:
        severity = Severity.LOW
    return priority, severity


def _usable_box(box: BBox) -> bool:
    """Allow YOLO rounding like the rules engine, retaining source coordinates for fixes."""
    t = EDGE_TOLERANCE
    return (
        -t <= box.x1 < box.x2 <= 1 + t
        and -t <= box.y1 < box.y2 <= 1 + t
        and box.x1 < 1 and box.y1 < 1 and box.x2 > 0 and box.y2 > 0
    )


def _compare_image(
    image: ImageRecord,
    detections: list[tuple[str, float, BBox]],
    class_to_id: dict[str, int],
    config: VerifyConfig,
) -> list[Issue]:
    """Compare detector predictions against valid human annotations on one image."""
    # Store all detections >= store_threshold (default 0.3) so UI can render them.
    image.predictions = [
        Prediction(
            class_id=class_to_id[cls_name],
            class_name=cls_name,
            confidence=round(conf, 4),
            bbox=bbox,
        )
        for cls_name, conf, bbox in detections
        if conf >= config.store_threshold and cls_name in class_to_id
    ]

    confident = sorted(
        [
            (cls_name, conf, bbox)
            for cls_name, conf, bbox in detections
            if conf >= config.flag_threshold and cls_name in class_to_id
        ],
        key=lambda item: item[1],
        reverse=True,
    )

    valid_anns = [ann for ann in image.annotations if _usable_box(ann.bbox)]
    issues: list[Issue] = []

    matched_ann_indices: set[int] = set()
    wrong_class_ann_indices: set[int] = set()
    consumed_det_indices: set[int] = set()
    flagged_missing_boxes: list[tuple[str, BBox]] = []

    # Pass 1: Identify strong same-class matches (IoU >= iou_match) so they are
    # never misclassified as WRONG_CLASS or BAD_BOX_POSITION.
    for det_idx, (det_cls, _conf, det_bbox) in enumerate(confident):
        best_same_idx: Optional[int] = None
        best_same_iou = 0.0
        for ann_idx, ann in enumerate(valid_anns):
            if ann_idx in matched_ann_indices or ann.class_name != det_cls:
                continue
            iou = det_bbox.iou(ann.bbox)
            if iou >= config.iou_match and iou > best_same_iou:
                best_same_iou = iou
                best_same_idx = ann_idx
        if best_same_idx is not None:
            matched_ann_indices.add(best_same_idx)
            consumed_det_indices.add(det_idx)

    # Pass 2: Check MISSING_ANNOTATION and WRONG_CLASS for remaining detections.
    for det_idx, (det_cls, conf, det_bbox) in enumerate(confident):
        if det_idx in consumed_det_indices:
            continue

        best_any_idx: Optional[int] = None
        best_any_iou = 0.0
        best_same_iou = 0.0
        for ann_idx, ann in enumerate(valid_anns):
            iou = det_bbox.iou(ann.bbox)
            if ann.class_name == det_cls:
                best_same_iou = max(best_same_iou, iou)
            if iou > best_any_iou:
                best_any_iou = iou
                best_any_idx = ann_idx

        # Loose overlap only explains a detection within its own class.
        # Strong cross-class overlap remains a possible class correction.
        if best_same_iou < config.iou_loose and best_any_iou < config.iou_match:
            # Suppress duplicate missing-annotation flags for the same object.
            is_dup = any(
                prev_cls == det_cls and det_bbox.iou(prev_box) >= config.iou_match
                for prev_cls, prev_box in flagged_missing_boxes
            )
            if not is_dup:
                flagged_missing_boxes.append((det_cls, det_bbox))
                consumed_det_indices.add(det_idx)
                priority, severity = _priority_and_severity(conf, IssueType.MISSING_ANNOTATION)
                issues.append(
                    Issue(
                        issue_id="",
                        image_id=image.image_id,
                        type=IssueType.MISSING_ANNOTATION,
                        source=Source.AI,
                        severity=severity,
                        priority_score=priority,
                        confidence=round(conf, 4),
                        class_name=det_cls,
                        bbox=det_bbox,
                        message=(
                            f"Suspected missing annotation: detector sees '{det_cls}' "
                            f"({conf:.0%} confidence) with no nearby same-class label."
                        ),
                    )
                )
        elif best_any_iou >= config.iou_match and best_any_idx is not None:
            ann = valid_anns[best_any_idx]
            # Only flag WRONG_CLASS if the annotation wasn't already matched by a
            # same-class detection and hasn't already been flagged for WRONG_CLASS.
            if (
                ann.class_name != det_cls
                and best_any_idx not in matched_ann_indices
                and best_any_idx not in wrong_class_ann_indices
            ):
                wrong_class_ann_indices.add(best_any_idx)
                consumed_det_indices.add(det_idx)
                priority, severity = _priority_and_severity(conf, IssueType.WRONG_CLASS)
                issues.append(
                    Issue(
                        issue_id="",
                        image_id=image.image_id,
                        type=IssueType.WRONG_CLASS,
                        source=Source.AI,
                        severity=severity,
                        priority_score=priority,
                        confidence=round(conf, 4),
                        class_name=ann.class_name,
                        suggested_class=det_cls,
                        bbox=ann.bbox,
                        message=(
                            f"Suspected wrong class: label says '{ann.class_name}', "
                            f"but detector sees '{det_cls}' ({conf:.0%} confidence, IoU {best_any_iou:.2f})."
                        ),
                    )
                )

    # Pass 3: Check BAD_BOX_POSITION for remaining annotations with a nearby same-class detection.
    for ann_idx, ann in enumerate(valid_anns):
        if ann_idx in matched_ann_indices or ann_idx in wrong_class_ann_indices:
            continue

        best_det_idx: Optional[int] = None
        best_det_iou = 0.0
        for det_idx, (det_cls, _conf, det_bbox) in enumerate(confident):
            if det_idx in consumed_det_indices or det_cls != ann.class_name:
                continue
            iou = det_bbox.iou(ann.bbox)
            if config.iou_loose <= iou < config.iou_match and iou > best_det_iou:
                best_det_iou = iou
                best_det_idx = det_idx

        if best_det_idx is not None:
            _det_cls, conf, det_bbox = confident[best_det_idx]
            consumed_det_indices.add(best_det_idx)
            priority, severity = _priority_and_severity(conf, IssueType.BAD_BOX_POSITION)
            issues.append(
                Issue(
                    issue_id="",
                    image_id=image.image_id,
                    type=IssueType.BAD_BOX_POSITION,
                    source=Source.AI,
                    severity=severity,
                    priority_score=priority,
                    confidence=round(conf, 4),
                    class_name=ann.class_name,
                    bbox=ann.bbox,
                    suggested_bbox=det_bbox,
                    message=(
                        f"Suspected misplaced box: '{ann.class_name}' label overlaps "
                        f"detector box ({conf:.0%} confidence) by only {best_det_iou:.0%} IoU."
                    ),
                )
            )

    return issues


def verify_images(
    root: str | Path,
    images: list[ImageRecord],
    class_names: list[str],
    *,
    flag_threshold: float = 0.7,
    progress: Optional[ProgressFn] = None,
    config: Optional[VerifyConfig] = None,
    detector: Optional[Any] = None,
    skipped_images: Optional[list[dict[str, str]]] = None,
) -> tuple[list[Issue], ModelInfo]:
    """Run the detector on every decodable image and compare with annotations.

    Side effect: fills image.predictions (all detections >= 0.3 confidence,
    so the UI can draw them) on the ImageRecord objects passed in.

    Corrupt/unreadable images are logged and skipped without crashing the audit.
    Systemic model initialization or inference errors propagate with diagnostic
    context so they are never silently reported as a clean dataset.

    Returns (issues, model_info). Issues: MISSING_ANNOTATION, WRONG_CLASS,
    BAD_BOX_POSITION, all with source=Source.AI, confidence and
    priority_score set. issue_id may be "" (pipeline assigns).
    """
    cfg = config if config is not None else VerifyConfig(flag_threshold=flag_threshold)
    det = detector if detector is not None else ObjectDetector(
        model_name=cfg.model_name,
        store_threshold=cfg.store_threshold,
    )

    root_path = Path(root)
    class_to_id = {name: idx for idx, name in enumerate(class_names)}
    all_issues: list[Issue] = []

    total = len(images)
    processed = 0
    t_start = time.perf_counter()

    for idx, image in enumerate(images):
        if progress is not None and total > 0:
            progress(idx / total, f"AI verifying {image.image_id} ({idx + 1}/{total})")

        if image.width is None or image.height is None:
            reason = "missing image dimensions (marked corrupt at load time)"
            logger.warning("Skipping %s: %s", image.image_id, reason)
            if skipped_images is not None:
                skipped_images.append({"image_id": image.image_id, "reason": reason})
            image.predictions = []
            continue

        img_path = root_path / image.path
        try:
            detections = det.detect(
                img_path,
                class_names=class_names,
                min_confidence=cfg.store_threshold,
            )
            processed += 1
        except (CorruptImageError, UnidentifiedImageError, FileNotFoundError) as exc:
            reason = f"corrupt or unreadable image ({exc})"
            logger.warning("Skipping %s: %s", image.image_id, reason)
            if skipped_images is not None:
                skipped_images.append({"image_id": image.image_id, "reason": reason})
            image.predictions = []
            continue
        except Exception as exc:
            raise RuntimeError(
                f"AI inference failed on '{image.image_id}' using model "
                f"'{getattr(det, 'model_name', cfg.model_name)}': {exc}"
            ) from exc

        all_issues.extend(_compare_image(image, detections, class_to_id, cfg))

    elapsed = time.perf_counter() - t_start
    sec_per_image: Optional[float] = round(elapsed / processed, 4) if processed > 0 else None

    if total > 0 and processed == 0:
        logger.warning(
            "AI verification skipped all %d images (no valid images processed).",
            total,
        )

    if progress is not None:
        progress(1.0, f"AI verification complete ({processed}/{total} images)")

    model_info = ModelInfo(
        name=getattr(det, "model_name", cfg.model_name),
        weights=getattr(det, "weights_name", ""),
        device=getattr(det, "device", "cpu"),
        flag_threshold=cfg.flag_threshold,
        seconds_per_image=sec_per_image,
    )
    return all_issues, model_info
