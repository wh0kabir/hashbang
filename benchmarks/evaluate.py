"""Benchmark evaluation engine (owner: C).

Compares an AuditReport (audit_report.json) against planted-error ground truth
(ground_truth.json) using deterministic one-to-one matching, computes per-type
and overall precision/recall/F1, optionally runs a confidence threshold sweep
reusing cached detector predictions, and writes results.json, results.md, and
a summary bar-chart PNG.
"""
from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from PIL import Image, ImageDraw

from ai_engine.verify import VerifyConfig, verify_images
from shared.schema import AuditReport, BBox, Issue, IssueType, Source, load_report

BOX_ISSUE_TYPES = {
    IssueType.MISSING_ANNOTATION.value,
    IssueType.WRONG_CLASS.value,
    IssueType.BAD_BOX_POSITION.value,
    IssueType.INVALID_ANNOTATION.value,
}
DUPLICATE_ISSUE_TYPES = {
    IssueType.DUPLICATE_IMAGE.value,
    IssueType.NEAR_DUPLICATE_IMAGE.value,
}
DEFAULT_SWEEP_THRESHOLDS = (0.5, 0.6, 0.7, 0.8)


@dataclass
class MatchResult:
    matched_pairs: list[tuple[int, int]]  # (issue_idx, gt_idx)
    unmatched_issue_indices: list[int]
    missed_gt_indices: list[int]


def _safe_div(num: float, den: float) -> float:
    return num / den if den > 0 else 0.0


def _compute_f1(precision: float, recall: float) -> float:
    return _safe_div(2.0 * precision * recall, precision + recall)


def _gt_box(gt: dict[str, Any]) -> Optional[BBox]:
    box = gt.get("box")
    if isinstance(box, (list, tuple)) and len(box) == 4:
        return BBox(x1=float(box[0]), y1=float(box[1]), x2=float(box[2]), y2=float(box[3]))
    return None


def _issue_box_iou(issue: Issue, gt_box: BBox) -> float:
    """Compute best IoU between an issue's box(es) and the ground-truth box.

    For BAD_BOX_POSITION, `issue.bbox` is the dataset's (corrupted) annotation
    box and `issue.suggested_bbox` is the detector's (original) box. Checking
    both handles ground-truth files that record either the original or the
    corrupted box coordinates.
    """
    best = 0.0
    if issue.bbox is not None:
        best = max(best, gt_box.iou(issue.bbox))
    if issue.suggested_bbox is not None:
        best = max(best, gt_box.iou(issue.suggested_bbox))
    return best


def _duplicate_pair_matches(issue: Issue, gt: dict[str, Any]) -> bool:
    """Match a duplicate issue against either image in the planted pair."""
    gt_img = str(gt.get("image_id", ""))
    detail = str(gt.get("detail", ""))
    orig_img = gt.get("original_image_id") or gt.get("related_image_id")

    issue_ids = {issue.image_id}
    if issue.related_image_id:
        issue_ids.add(issue.related_image_id)

    if gt_img in issue_ids:
        return True
    if orig_img and str(orig_img) in issue_ids:
        return True

    # Fallback: check if original image_id or basename appears in detail text.
    for iid in issue_ids:
        if iid and (iid in detail or Path(iid).name in detail):
            return True
    return False


def match_issues_to_ground_truth(
    issues: list[Issue],
    ground_truth: list[dict[str, Any]],
    *,
    iou_threshold: float = 0.3,
) -> MatchResult:
    """Deterministic one-to-one matching of detected issues to planted errors."""
    candidates: list[tuple[float, float, int, int]] = []

    for iss_idx, issue in enumerate(issues):
        iss_type = issue.type.value
        for gt_idx, gt in enumerate(ground_truth):
            if str(gt.get("type", "")) != iss_type:
                continue

            if iss_type in DUPLICATE_ISSUE_TYPES:
                if not _duplicate_pair_matches(issue, gt):
                    continue
                score_iou = 1.0
            else:
                if issue.image_id != str(gt.get("image_id", "")):
                    continue
                gt_b = _gt_box(gt)
                if iss_type in BOX_ISSUE_TYPES and gt_b is not None:
                    score_iou = _issue_box_iou(issue, gt_b)
                    if score_iou < iou_threshold:
                        continue
                else:
                    score_iou = 1.0

            candidates.append((score_iou, issue.priority_score, iss_idx, gt_idx))

    # Deterministic greedy assignment: highest IoU, then highest priority, then lowest indices.
    candidates.sort(key=lambda x: (-x[0], -x[1], x[2], x[3]))

    used_issues: set[int] = set()
    used_gts: set[int] = set()
    matched_pairs: list[tuple[int, int]] = []

    for _iou, _prio, iss_idx, gt_idx in candidates:
        if iss_idx in used_issues or gt_idx in used_gts:
            continue
        used_issues.add(iss_idx)
        used_gts.add(gt_idx)
        matched_pairs.append((iss_idx, gt_idx))

    unmatched_issues = [i for i in range(len(issues)) if i not in used_issues]
    missed_gts = [g for g in range(len(ground_truth)) if g not in used_gts]
    return MatchResult(
        matched_pairs=matched_pairs,
        unmatched_issue_indices=unmatched_issues,
        missed_gt_indices=missed_gts,
    )


def compute_metrics(
    issues: list[Issue],
    ground_truth: list[dict[str, Any]],
    *,
    iou_threshold: float = 0.3,
) -> dict[str, Any]:
    """Compute per-type and overall evaluation metrics."""
    match = match_issues_to_ground_truth(issues, ground_truth, iou_threshold=iou_threshold)

    all_types = sorted(
        {iss.type.value for iss in issues} | {str(gt.get("type", "")) for gt in ground_truth}
    )

    matched_by_type: dict[str, int] = {t: 0 for t in all_types}
    for _iss_idx, gt_idx in match.matched_pairs:
        t = str(ground_truth[gt_idx].get("type", ""))
        matched_by_type[t] = matched_by_type.get(t, 0) + 1

    injected_by_type: dict[str, int] = {t: 0 for t in all_types}
    for gt in ground_truth:
        t = str(gt.get("type", ""))
        injected_by_type[t] = injected_by_type.get(t, 0) + 1

    detected_by_type: dict[str, int] = {t: 0 for t in all_types}
    for iss in issues:
        t = iss.type.value
        detected_by_type[t] = detected_by_type.get(t, 0) + 1

    per_type: dict[str, dict[str, Any]] = {}
    for t in all_types:
        inj = injected_by_type[t]
        det = detected_by_type[t]
        tp = matched_by_type[t]
        prec = _safe_div(tp, det)
        rec = _safe_div(tp, inj)
        f1 = _compute_f1(prec, rec)
        per_type[t] = {
            "injected": inj,
            "detected": det,
            "matched": tp,
            "unmatched_flags": det - tp,
            "missed": inj - tp,
            "precision_lower_bound": round(prec, 4),
            "recall": round(rec, 4),
            "f1": round(f1, 4),
        }

    total_inj = len(ground_truth)
    total_det = len(issues)
    total_tp = len(match.matched_pairs)
    overall_prec = _safe_div(total_tp, total_det)
    overall_rec = _safe_div(total_tp, total_inj)
    overall_f1 = _compute_f1(overall_prec, overall_rec)

    return {
        "per_type": per_type,
        "overall": {
            "injected": total_inj,
            "detected": total_det,
            "matched": total_tp,
            "unmatched_flags": total_det - total_tp,
            "missed": total_inj - total_tp,
            "precision_lower_bound": round(overall_prec, 4),
            "recall": round(overall_rec, 4),
            "f1": round(overall_f1, 4),
        },
    }


def run_threshold_sweep(
    report: AuditReport,
    ground_truth: list[dict[str, Any]],
    *,
    dataset_root: Optional[str | Path] = None,
    thresholds: tuple[float, ...] = DEFAULT_SWEEP_THRESHOLDS,
    iou_threshold: float = 0.3,
) -> list[dict[str, Any]]:
    """Sweep AI flag_threshold values reusing cached detector predictions."""
    root = Path(dataset_root) if dataset_root is not None else Path(report.dataset.root)
    non_ai_issues = [iss for iss in report.issues if iss.source != Source.AI]

    rows: list[dict[str, Any]] = []
    for thresh in thresholds:
        images_copy = [im.model_copy(deep=True) for im in report.images]
        ai_issues, _info = verify_images(
            root,
            images_copy,
            report.dataset.class_names,
            config=VerifyConfig(flag_threshold=float(thresh)),
        )
        combined = non_ai_issues + ai_issues
        metrics = compute_metrics(combined, ground_truth, iou_threshold=iou_threshold)
        ov = metrics["overall"]
        rows.append(
            {
                "flag_threshold": float(thresh),
                "injected": ov["injected"],
                "detected": ov["detected"],
                "matched": ov["matched"],
                "precision_lower_bound": ov["precision_lower_bound"],
                "recall": ov["recall"],
                "f1": ov["f1"],
            }
        )
    return rows


def render_bar_chart_png(per_type: dict[str, dict[str, Any]], out_path: str | Path) -> None:
    """Render a clean per-type Recall & Precision bar chart PNG using Pillow."""
    width, height = 960, 520
    bg = (15, 23, 42)
    fg = (241, 245, 249)
    muted = (148, 163, 184)
    grid = (51, 65, 85)
    rec_color = (56, 189, 248)   # sky blue
    prec_color = (52, 211, 153)  # emerald

    img = Image.new("RGB", (width, height), bg)
    draw = ImageDraw.Draw(img)

    draw.text((40, 22), "DataLens AI — Benchmark Recall & Precision (Lower Bound) by Issue Type", fill=fg)
    # Legend
    draw.rectangle([40, 52, 56, 66], fill=rec_color)
    draw.text((64, 52), "Recall", fill=fg)
    draw.rectangle([140, 52, 156, 66], fill=prec_color)
    draw.text((164, 52), "Precision (lower bound)", fill=fg)

    left, top, right, bottom = 70, 95, width - 40, height - 95
    chart_h = bottom - top

    for pct in (0, 25, 50, 75, 100):
        y = bottom - int((pct / 100.0) * chart_h)
        draw.line([(left, y), (right, y)], fill=grid, width=1)
        draw.text((20, y - 6), f"{pct}%", fill=muted)

    types = list(per_type.keys())
    if types:
        group_w = (right - left) / len(types)
        bar_w = max(10, min(32, int(group_w * 0.28)))
        for idx, t in enumerate(types):
            stats = per_type[t]
            cx = left + int((idx + 0.5) * group_w)
            rec_h = int(stats["recall"] * chart_h)
            prec_h = int(stats["precision_lower_bound"] * chart_h)

            draw.rectangle([cx - bar_w - 3, bottom - rec_h, cx - 3, bottom], fill=rec_color)
            draw.rectangle([cx + 3, bottom - prec_h, cx + 3 + bar_w, bottom], fill=prec_color)

            short_label = t.replace("_annotation", "").replace("_image", "")
            draw.text((cx - 35, bottom + 10), short_label[:12], fill=fg)
            draw.text((cx - 35, bottom + 26), f"R:{stats['recall']:.0%}", fill=rec_color)

    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, format="PNG")


def format_results_markdown(results: dict[str, Any]) -> str:
    """Format benchmark results into a readable Markdown report with caveats."""
    ov = results["overall"]
    timing = results["timing"]
    lines = [
        "# DataLens AI — Benchmark Evaluation Results",
        "",
        "## Overall Summary",
        "",
        f"- **Injected errors:** {ov['injected']}",
        f"- **Matched planted errors (TP):** {ov['matched']}",
        f"- **Total flagged issues:** {ov['detected']} (unmatched flags: {ov['unmatched_flags']})",
        f"- **Missed planted errors (FN):** {ov['missed']}",
        f"- **Recall:** {ov['recall']:.1%}",
        f"- **Precision against injected errors (lower bound):** {ov['precision_lower_bound']:.1%}",
        f"- **F1 score:** {ov['f1']:.1%}",
        f"- **Processing time:** {timing['total_seconds']:.2f}s total ({timing['seconds_per_image']:.4f}s/image)",
        "",
        "## Per-Type Breakdown",
        "",
        "| Issue Type | Injected | Detected | Matched | Unmatched Flags | Missed | Precision (Lower Bound) | Recall | F1 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for t, s in results["per_type"].items():
        lines.append(
            f"| `{t}` | {s['injected']} | {s['detected']} | {s['matched']} | "
            f"{s['unmatched_flags']} | {s['missed']} | {s['precision_lower_bound']:.1%} | "
            f"{s['recall']:.1%} | {s['f1']:.1%} |"
        )

    sweep = results.get("threshold_sweep") or []
    if sweep:
        lines.extend(
            [
                "",
                "## Confidence Threshold Sweep",
                "",
                "| `flag_threshold` | Injected | Detected | Matched | Precision (Lower Bound) | Recall | F1 |",
                "|---:|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for row in sweep:
            lines.append(
                f"| {row['flag_threshold']:.1f} | {row['injected']} | {row['detected']} | "
                f"{row['matched']} | {row['precision_lower_bound']:.1%} | {row['recall']:.1%} | {row['f1']:.1%} |"
            )
        lines.append(
            "\n*Note: Any default threshold selected from this table is tuned on this benchmark, "
            "not independently validated on a held-out dataset.*"
        )

    lines.extend(
        [
            "",
            "## Methodology & Honest Limitations",
            "",
            "- **Matching rule:** One-to-one deterministic matching requiring identical `type` and `image_id` "
            "(for box issues, IoU >= 0.30 against either `bbox` or `suggested_bbox`; for duplicate issues, a match on either image in the recorded pair).",
            "- **Precision caveat:** Precision against injected errors is a **lower bound**, not an independently verified real-world false-positive rate. "
            "COCO128 contains natural annotation mistakes, so unmatched flags are not automatically false positives.",
            "- **COCO128 overlap caveat:** The detector (`fasterrcnn_mobilenet_v3_large_fpn`) is pretrained on COCO, and COCO128 is derived from COCO. "
            "Recall on COCO128 may therefore overestimate performance on unseen datasets.",
            "- **Round 1 scope:** We have not yet demonstrated that training a downstream model on corrected datasets improves model accuracy (planned for Round 2).",
        ]
    )
    return "\n".join(lines) + "\n"


def evaluate_report(
    report_path: str | Path,
    ground_truth_path: str | Path,
    *,
    out_json: str | Path = "benchmarks/results.json",
    out_md: str | Path = "benchmarks/results.md",
    out_chart: Optional[str | Path] = "benchmarks/results_chart.png",
    dataset_root: Optional[str | Path] = None,
    run_sweep: bool = False,
    iou_threshold: float = 0.3,
) -> dict[str, Any]:
    """Run full benchmark evaluation and write JSON, Markdown, and chart outputs."""
    report = load_report(report_path)
    gt_data = json.loads(Path(ground_truth_path).read_text(encoding="utf-8"))
    if not isinstance(gt_data, list):
        raise ValueError("ground_truth.json must contain a JSON list of error records.")

    metrics = compute_metrics(report.issues, gt_data, iou_threshold=iou_threshold)
    sec_per_img = (
        report.model.seconds_per_image
        if report.model and report.model.seconds_per_image is not None
        else _safe_div(report.summary.processing_seconds, report.summary.total_images)
    )

    results: dict[str, Any] = {
        "report_path": str(report_path),
        "ground_truth_path": str(ground_truth_path),
        "iou_match_threshold": iou_threshold,
        "timing": {
            "total_seconds": round(report.summary.processing_seconds, 4),
            "seconds_per_image": round(float(sec_per_img), 4),
            "total_images": report.summary.total_images,
        },
        "per_type": metrics["per_type"],
        "overall": metrics["overall"],
    }

    if run_sweep:
        results["threshold_sweep"] = run_threshold_sweep(
            report,
            gt_data,
            dataset_root=dataset_root,
            iou_threshold=iou_threshold,
        )

    out_json_p = Path(out_json)
    out_json_p.parent.mkdir(parents=True, exist_ok=True)
    out_json_p.write_text(json.dumps(results, indent=2), encoding="utf-8")

    out_md_p = Path(out_md)
    out_md_p.parent.mkdir(parents=True, exist_ok=True)
    out_md_p.write_text(format_results_markdown(results), encoding="utf-8")

    if out_chart is not None:
        render_bar_chart_png(metrics["per_type"], out_chart)

    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate DataLens AI AuditReport against ground truth.")
    parser.add_argument("--report", required=True, help="Path to audit_report.json")
    parser.add_argument("--ground-truth", required=True, help="Path to ground_truth.json")
    parser.add_argument("--dataset", default=None, help="Dataset root for threshold sweep (optional)")
    parser.add_argument("--out-json", default="benchmarks/results.json")
    parser.add_argument("--out-md", default="benchmarks/results.md")
    parser.add_argument("--out-chart", default="benchmarks/results_chart.png")
    parser.add_argument("--sweep", action="store_true", help="Run flag_threshold sweep (0.5, 0.6, 0.7, 0.8)")
    args = parser.parse_args()

    res = evaluate_report(
        args.report,
        args.ground_truth,
        out_json=args.out_json,
        out_md=args.out_md,
        out_chart=args.out_chart,
        dataset_root=args.dataset,
        run_sweep=args.sweep,
    )
    ov = res["overall"]
    print(
        f"Evaluated: matched {ov['matched']}/{ov['injected']} planted errors "
        f"(Recall={ov['recall']:.1%}, Precision_LB={ov['precision_lower_bound']:.1%}, F1={ov['f1']:.1%})"
    )


if __name__ == "__main__":
    main()
