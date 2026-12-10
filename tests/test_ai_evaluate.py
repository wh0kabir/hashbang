"""Synthetic unit tests for benchmarks.evaluate (test fixtures only)."""
from __future__ import annotations

import json
from pathlib import Path

from benchmarks.evaluate import compute_metrics, evaluate_report, match_issues_to_ground_truth
from shared.schema import (
    AuditReport,
    BBox,
    DatasetInfo,
    ImageRecord,
    Issue,
    IssueType,
    ModelInfo,
    Severity,
    Source,
    Summary,
    save_report,
)


def _issue(
    issue_id: str,
    image_id: str,
    itype: IssueType,
    *,
    bbox: BBox | None = None,
    suggested_bbox: BBox | None = None,
    related_image_id: str | None = None,
    priority: float = 0.8,
) -> Issue:
    return Issue(
        issue_id=issue_id,
        image_id=image_id,
        type=itype,
        source=Source.AI if itype in {IssueType.MISSING_ANNOTATION, IssueType.WRONG_CLASS, IssueType.BAD_BOX_POSITION} else Source.RULES,
        severity=Severity.HIGH,
        priority_score=priority,
        bbox=bbox,
        suggested_bbox=suggested_bbox,
        related_image_id=related_image_id,
        message="Synthetic test fixture issue.",
    )


def test_one_to_one_box_matching_and_bad_box_both_conventions():
    gt = [
        {
            "image_id": "images/1.jpg",
            "type": "missing_annotation",
            "detail": "synthetic missing",
            "box": [0.1, 0.1, 0.5, 0.5],
        },
        {
            "image_id": "images/2.jpg",
            "type": "bad_box_position",
            "detail": "synthetic shifted",
            "box": [0.0, 0.0, 0.4, 0.4],  # original box recorded in GT
        },
    ]
    issues = [
        # Two detections for the single missing annotation -> only one should match
        _issue("ISS-0001", "images/1.jpg", IssueType.MISSING_ANNOTATION, bbox=BBox(x1=0.1, y1=0.1, x2=0.5, y2=0.5), priority=0.9),
        _issue("ISS-0002", "images/1.jpg", IssueType.MISSING_ANNOTATION, bbox=BBox(x1=0.12, y1=0.12, x2=0.48, y2=0.48), priority=0.75),
        # BAD_BOX_POSITION where bbox is shifted (IoU 0.0) and suggested_bbox matches original GT box
        _issue(
            "ISS-0003",
            "images/2.jpg",
            IssueType.BAD_BOX_POSITION,
            bbox=BBox(x1=0.5, y1=0.5, x2=0.9, y2=0.9),
            suggested_bbox=BBox(x1=0.0, y1=0.0, x2=0.4, y2=0.4),
        ),
    ]

    match = match_issues_to_ground_truth(issues, gt, iou_threshold=0.3)
    assert len(match.matched_pairs) == 2
    assert match.unmatched_issue_indices == [1]
    assert match.missed_gt_indices == []


def test_duplicate_pair_matching_either_image():
    gt = [
        {
            "image_id": "images/copy_1.jpg",
            "type": "duplicate_image",
            "detail": "exact copy of images/orig_1.jpg",
        },
        {
            "image_id": "images/near_1.jpg",
            "type": "near_duplicate_image",
            "detail": "near copy of images/orig_2.jpg",
        },
    ]
    issues = [
        # Flagged on the original image with related_image_id pointing to copy
        _issue("ISS-0001", "images/orig_1.jpg", IssueType.DUPLICATE_IMAGE, related_image_id="images/copy_1.jpg"),
        # Flagged on the original image mentioned only in detail
        _issue("ISS-0002", "images/orig_2.jpg", IssueType.NEAR_DUPLICATE_IMAGE),
    ]

    metrics = compute_metrics(issues, gt)
    assert metrics["overall"]["matched"] == 2
    assert metrics["overall"]["recall"] == 1.0
    assert metrics["overall"]["precision_lower_bound"] == 1.0


def test_zero_denominators_handled_cleanly():
    metrics_empty = compute_metrics([], [])
    assert metrics_empty["overall"]["precision_lower_bound"] == 0.0
    assert metrics_empty["overall"]["recall"] == 0.0
    assert metrics_empty["overall"]["f1"] == 0.0

    gt_only = [{"image_id": "images/1.jpg", "type": "corrupt_image", "detail": "synthetic"}]
    metrics_no_det = compute_metrics([], gt_only)
    assert metrics_no_det["overall"]["recall"] == 0.0
    assert metrics_no_det["overall"]["precision_lower_bound"] == 0.0
    assert metrics_no_det["overall"]["missed"] == 1


def test_evaluate_report_end_to_end_synthetic(tmp_path: Path):
    report = AuditReport(
        dataset=DatasetInfo(name="synthetic", root=str(tmp_path), class_names=["person"], num_images=2, num_annotations=1),
        model=ModelInfo(name="fake", weights="V1", device="cpu", flag_threshold=0.7, seconds_per_image=0.5),
        summary=Summary(
            total_images=2,
            flagged_images=1,
            total_issues=1,
            issues_by_type={"missing_annotation": 1},
            issues_by_severity={"high": 1},
            quality_score=50.0,
            processing_seconds=1.0,
        ),
        images=[
            ImageRecord(image_id="images/1.jpg", path="images/1.jpg", width=100, height=100),
            ImageRecord(image_id="images/2.jpg", path="images/2.jpg", width=100, height=100),
        ],
        issues=[
            _issue("ISS-0001", "images/1.jpg", IssueType.MISSING_ANNOTATION, bbox=BBox(x1=0.1, y1=0.1, x2=0.5, y2=0.5)),
        ],
    )
    report_path = tmp_path / "audit_report.json"
    save_report(report, report_path)

    gt_path = tmp_path / "ground_truth.json"
    gt_path.write_text(
        json.dumps([
            {"image_id": "images/1.jpg", "type": "missing_annotation", "detail": "synthetic", "box": [0.1, 0.1, 0.5, 0.5]},
            {"image_id": "images/2.jpg", "type": "empty_label", "detail": "synthetic"},
        ]),
        encoding="utf-8",
    )

    out_json = tmp_path / "results.json"
    out_md = tmp_path / "results.md"
    out_chart = tmp_path / "results_chart.png"

    res = evaluate_report(
        report_path,
        gt_path,
        out_json=out_json,
        out_md=out_md,
        out_chart=out_chart,
    )

    assert out_json.exists()
    assert out_md.exists()
    assert out_chart.exists() and out_chart.stat().st_size > 0
    assert res["overall"]["matched"] == 1
    assert res["overall"]["injected"] == 2
    assert abs(res["overall"]["recall"] - 0.5) < 1e-4
    assert abs(res["overall"]["precision_lower_bound"] - 1.0) < 1e-4
    assert "lower bound" in out_md.read_text(encoding="utf-8").lower()


def test_duplicate_partial_filename_1_vs_11_does_not_match():
    gt = [
        {
            "image_id": "images/copy_11.jpg",
            "type": "duplicate_image",
            "detail": "exact copy of images/11.jpg",
        }
    ]
    # Issue is for images/1.jpg with related_image_id images/copy_1.jpg -> must NOT match 11.jpg!
    issues = [
        _issue("ISS-0001", "images/1.jpg", IssueType.DUPLICATE_IMAGE, related_image_id="images/copy_1.jpg"),
    ]
    metrics = compute_metrics(issues, gt)
    assert metrics["overall"]["matched"] == 0


def test_duplicate_pair_exact_reversed_and_unrelated_copy():
    gt = [
        {
            "image_id": "images/copy_a.jpg",
            "original_image_id": "images/orig.jpg",
            "type": "duplicate_image",
            "detail": "structured original_image_id",
        }
    ]
    # Unrelated copy sharing the same original -> must NOT match
    unrelated = [_issue("ISS-0001", "images/orig.jpg", IssueType.DUPLICATE_IMAGE, related_image_id="images/copy_b.jpg")]
    assert compute_metrics(unrelated, gt)["overall"]["matched"] == 0

    # Reversed pair (orig -> copy_a) -> MUST match
    reversed_pair = [_issue("ISS-0001", "images/orig.jpg", IssueType.DUPLICATE_IMAGE, related_image_id="images/copy_a.jpg")]
    assert compute_metrics(reversed_pair, gt)["overall"]["matched"] == 1

    # Direct pair (copy_a -> orig) -> MUST match
    direct_pair = [_issue("ISS-0001", "images/copy_a.jpg", IssueType.DUPLICATE_IMAGE, related_image_id="images/orig.jpg")]
    assert compute_metrics(direct_pair, gt)["overall"]["matched"] == 1


def test_duplicate_detail_only_and_competing_issues():
    gt = [
        {
            "image_id": "images/dup_1.jpg",
            "type": "near_duplicate_image",
            "detail": "near duplicate of 000000000009.jpg",
        }
    ]
    issues = [
        _issue("ISS-0001", "images/000000000009.jpg", IssueType.NEAR_DUPLICATE_IMAGE, related_image_id="images/dup_1.jpg", priority=0.9),
        _issue("ISS-0002", "images/dup_1.jpg", IssueType.NEAR_DUPLICATE_IMAGE, related_image_id="images/000000000009.jpg", priority=0.5),
    ]
    metrics = compute_metrics(issues, gt)
    assert metrics["overall"]["matched"] == 1
    assert metrics["overall"]["unmatched_flags"] == 1


def test_maximum_cardinality_matching_avoids_greedy_blocking():
    # Issue 1 (higher priority) overlaps both GT A (IoU 1.0) and GT B (IoU 0.5).
    # Issue 2 (lower priority) ONLY overlaps GT A (IoU 0.8).
    # Greedy matching would pair Issue 1 -> GT A, leaving Issue 2 unmatched.
    # Maximum-cardinality matching pairs Issue 1 -> GT B and Issue 2 -> GT A (2 matches).
    gt = [
        {"image_id": "images/1.jpg", "type": "missing_annotation", "detail": "GT A", "box": [0.0, 0.0, 0.4, 0.4]},
        {"image_id": "images/1.jpg", "type": "missing_annotation", "detail": "GT B", "box": [0.2, 0.0, 0.6, 0.4]},
    ]
    issues = [
        _issue("ISS-0001", "images/1.jpg", IssueType.MISSING_ANNOTATION, bbox=BBox(x1=0.0, y1=0.0, x2=0.45, y2=0.4), priority=0.95),
        _issue("ISS-0002", "images/1.jpg", IssueType.MISSING_ANNOTATION, bbox=BBox(x1=0.0, y1=0.0, x2=0.35, y2=0.4), priority=0.75),
    ]
    match = match_issues_to_ground_truth(issues, gt, iou_threshold=0.3)
    assert len(match.matched_pairs) == 2


def test_malformed_ground_truth_raises_value_error():
    import pytest

    with pytest.raises(ValueError, match="invalid 'type'"):
        compute_metrics([], [{"image_id": "images/1.jpg", "type": "not_a_real_type"}])
    with pytest.raises(ValueError, match="malformed 'box'"):
        compute_metrics([], [{"image_id": "images/1.jpg", "type": "missing_annotation", "box": [0.1, 0.2]}])


def test_threshold_sweep_markdown_uses_threshold_verification_seconds():
    from benchmarks.evaluate import format_results_markdown

    md = format_results_markdown(
        {
            "overall": {"injected": 1, "matched": 1, "detected": 1, "unmatched_flags": 0, "missed": 0, "recall": 1.0, "precision_lower_bound": 1.0, "f1": 1.0},
            "timing": {"total_audit_seconds": 1.0, "total_audit_seconds_per_image": 0.5, "ai_seconds_per_processed_image": 0.4},
            "per_type": {},
            "threshold_sweep": [
                {"flag_threshold": 0.7, "injected": 1, "detected": 1, "matched": 1, "precision_lower_bound": 1.0, "recall": 1.0, "f1": 1.0, "threshold_verification_seconds": 0.123}
            ],
        }
    )
    assert "Threshold Verification (s)" in md
    assert "cached_retrieval_seconds" not in md
