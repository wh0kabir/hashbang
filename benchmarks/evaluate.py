"""Benchmark evaluation engine (owner: C).

Compares an AuditReport (audit_report.json) against planted-error ground truth
(ground_truth.json) using deterministic maximum-cardinality bipartite matching,
computes per-type and overall precision/recall/F1, optionally runs a confidence
threshold sweep reusing cached detector predictions, and writes results.json,
results.md, and a summary bar-chart PNG.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Optional

from PIL import Image, ImageDraw

# allow `python benchmarks/evaluate.py` (as in the README) as well as `python -m benchmarks.evaluate`
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from shared.schema import AuditReport, BBox, Issue, IssueType, Source, load_report  # noqa: E402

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
VALID_ISSUE_TYPES = {t.value for t in IssueType}
DEFAULT_SWEEP_THRESHOLDS = (0.5, 0.6, 0.7, 0.8)

_IMAGE_TOKEN_RE = re.compile(
    r"[A-Za-z0-9_./\\-]+\.(?:jpg|jpeg|png|bmp|webp|tif|tiff)",
    flags=re.IGNORECASE,
)


@dataclass
class MatchResult:
    matched_pairs: list[tuple[int, int]]  # (issue_idx, gt_idx)
    unmatched_issue_indices: list[int]
    missed_gt_indices: list[int]


def _safe_div(num: float, den: float) -> float:
    return num / den if den > 0 else 0.0


def _compute_f1(precision: float, recall: float) -> float:
    return _safe_div(2.0 * precision * recall, precision + recall)


def normalize_rel_path(path_str: str) -> str:
    """Normalize a relative image path consistently using POSIX separators."""
    cleaned = path_str.strip().replace("\\", "/")
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    cleaned = cleaned.lstrip("/")
    parts = [p for p in PurePosixPath(cleaned).parts if p not in ("", ".")]
    return "/".join(parts)


def validate_ground_truth(ground_truth: Any) -> list[dict[str, Any]]:
    """Validate ground_truth.json structure and return normalized list."""
    if not isinstance(ground_truth, list):
        raise ValueError("ground_truth.json must contain a JSON list of error records.")
    for idx, gt in enumerate(ground_truth):
        if not isinstance(gt, dict):
            raise ValueError(f"Ground-truth entry at index {idx} must be a JSON object.")
        image_id = gt.get("image_id")
        if not isinstance(image_id, str) or not image_id.strip():
            raise ValueError(f"Ground-truth entry at index {idx} is missing a valid 'image_id'.")
        err_type = gt.get("type")
        if not isinstance(err_type, str) or err_type not in VALID_ISSUE_TYPES:
            raise ValueError(
                f"Ground-truth entry at index {idx} has invalid 'type': {err_type!r}."
            )
        box = gt.get("box")
        if box is not None:
            if (
                not isinstance(box, (list, tuple))
                or len(box) != 4
                or not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v)) for v in box)
            ):
                raise ValueError(
                    f"Ground-truth entry at index {idx} has malformed 'box': {box!r}."
                )
    return ground_truth


def _gt_box(gt: dict[str, Any], key: str = "box") -> Optional[BBox]:
    box = gt.get(key)
    if isinstance(box, (list, tuple)) and len(box) == 4:
        return BBox(x1=float(box[0]), y1=float(box[1]), x2=float(box[2]), y2=float(box[3]))
    return None


def _issue_box_iou(issue: Issue, gt: dict[str, Any]) -> float:
    """Compute IoU between an issue and a ground-truth box record.

    If explicit `modified_box` / `original_box` fields are provided in ground
    truth, compare against `issue.bbox` / `issue.suggested_bbox` respectively.
    Otherwise, when only `box` is provided, compare against `issue.bbox` (and
    `issue.suggested_bbox` for BAD_BOX_POSITION where either original or
    corrupted box may be recorded).
    """
    mod_box = _gt_box(gt, "modified_box")
    orig_box = _gt_box(gt, "original_box")
    if mod_box is not None or orig_box is not None:
        best = 0.0
        if mod_box is not None and issue.bbox is not None:
            best = max(best, mod_box.iou(issue.bbox))
        if orig_box is not None and issue.suggested_bbox is not None:
            best = max(best, orig_box.iou(issue.suggested_bbox))
        return best

    gt_b = _gt_box(gt, "box")
    if gt_b is None:
        return 1.0
    best = 0.0
    if issue.bbox is not None:
        best = max(best, gt_b.iou(issue.bbox))
    if issue.type == IssueType.BAD_BOX_POSITION and issue.suggested_bbox is not None:
        best = max(best, gt_b.iou(issue.suggested_bbox))
    return best


def _extract_gt_original_tokens(gt: dict[str, Any]) -> tuple[Optional[str], list[str]]:
    """Return (structured_original_id, detail_image_tokens) for a duplicate GT entry."""
    orig = gt.get("original_image_id") or gt.get("related_image_id")
    if isinstance(orig, str) and orig.strip():
        return normalize_rel_path(orig), []

    detail = str(gt.get("detail", ""))
    gt_img = normalize_rel_path(str(gt.get("image_id", "")))
    tokens = []
    for raw_tok in _IMAGE_TOKEN_RE.findall(detail):
        norm_tok = normalize_rel_path(raw_tok)
        if norm_tok and norm_tok != gt_img and norm_tok != PurePosixPath(gt_img).name:
            tokens.append(norm_tok)
    return None, tokens


def _id_matches_token(image_id: str, token: str) -> bool:
    """Exact normalized path match, or exact basename match when token has no '/'."""
    norm_id = normalize_rel_path(image_id)
    norm_tok = normalize_rel_path(token)
    if "/" in norm_tok:
        return norm_id == norm_tok
    return PurePosixPath(norm_id).name == norm_tok


def _duplicate_pair_matches(issue: Issue, gt: dict[str, Any]) -> bool:
    """Match a duplicate issue against a planted duplicate ground-truth record.

    Rules:
    1. Normalize all relative image paths.
    2. Prefer structured `original_image_id` / `related_image_id` when present;
       otherwise extract exact image path/filename tokens from `detail` (never
       unrestricted substring matching, so `images/1.jpg` never matches `images/11.jpg`).
    3. When both the issue (`image_id` + `related_image_id`) and ground truth
       (`image_id` + original) identify two images, require the full pair to match
       (in either order).
    4. Documented fallback: when the rule issue lacks `related_image_id` or the
       ground truth lacks the original identity, a duplicate issue on either image
       of the planted pair counts as a match.
    """
    gt_copy = normalize_rel_path(str(gt.get("image_id", "")))
    gt_orig, detail_tokens = _extract_gt_original_tokens(gt)

    iss_primary = normalize_rel_path(issue.image_id)
    iss_related = normalize_rel_path(issue.related_image_id) if issue.related_image_id else None

    if iss_related is not None and (gt_orig is not None or detail_tokens):
        iss_pair = {iss_primary, iss_related}
        if gt_orig is not None:
            return iss_pair == {gt_copy, gt_orig}
        # Match gt_copy plus any exact detail token for the original image.
        return gt_copy in iss_pair and any(
            _id_matches_token(other, tok)
            for other in iss_pair
            if other != gt_copy
            for tok in detail_tokens
        )

    # Fallback when one side does not record the full pair.
    if iss_primary == gt_copy or (iss_related is not None and iss_related == gt_copy):
        return True
    if gt_orig is not None and (iss_primary == gt_orig or iss_related == gt_orig):
        return True
    for tok in detail_tokens:
        if _id_matches_token(iss_primary, tok) or (
            iss_related is not None and _id_matches_token(iss_related, tok)
        ):
            return True
    return False


def match_issues_to_ground_truth(
    issues: list[Issue],
    ground_truth: list[dict[str, Any]],
    *,
    iou_threshold: float = 0.3,
) -> MatchResult:
    """Deterministic maximum-cardinality one-to-one matching (Kuhn's algorithm)."""
    validate_ground_truth(ground_truth)

    adj: dict[int, list[int]] = {}
    for iss_idx, issue in enumerate(issues):
        iss_type = issue.type.value
        iss_img = normalize_rel_path(issue.image_id)
        scored_edges: list[tuple[float, int]] = []

        for gt_idx, gt in enumerate(ground_truth):
            if str(gt.get("type", "")) != iss_type:
                continue

            if iss_type in DUPLICATE_ISSUE_TYPES:
                if not _duplicate_pair_matches(issue, gt):
                    continue
                edge_iou = 1.0
            else:
                if iss_img != normalize_rel_path(str(gt.get("image_id", ""))):
                    continue
                if iss_type in BOX_ISSUE_TYPES and (
                    _gt_box(gt, "box") is not None
                    or _gt_box(gt, "modified_box") is not None
                    or _gt_box(gt, "original_box") is not None
                ):
                    edge_iou = _issue_box_iou(issue, gt)
                    if edge_iou < iou_threshold:
                        continue
                else:
                    edge_iou = 1.0

            scored_edges.append((edge_iou, gt_idx))

        # Deterministic edge ordering: highest IoU first, then lowest gt_idx.
        scored_edges.sort(key=lambda x: (-x[0], x[1]))
        adj[iss_idx] = [gt_idx for _iou, gt_idx in scored_edges]

    # Deterministic issue ordering: highest priority first, then issue_id, image_id, index.
    ordered_issues = sorted(
        range(len(issues)),
        key=lambda i: (-issues[i].priority_score, issues[i].issue_id, issues[i].image_id, i),
    )

    gt_to_issue: dict[int, int] = {}

    def _try_augment(iss_idx: int, visited_gt: set[int]) -> bool:
        for gt_idx in adj.get(iss_idx, []):
            if gt_idx in visited_gt:
                continue
            visited_gt.add(gt_idx)
            if gt_idx not in gt_to_issue or _try_augment(gt_to_issue[gt_idx], visited_gt):
                gt_to_issue[gt_idx] = iss_idx
                return True
        return False

    for iss_idx in ordered_issues:
        _try_augment(iss_idx, set())

    matched_pairs = sorted((iss_idx, gt_idx) for gt_idx, iss_idx in gt_to_issue.items())
    used_issues = {iss_idx for iss_idx, _ in matched_pairs}
    used_gts = {gt_idx for _, gt_idx in matched_pairs}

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
    validate_ground_truth(ground_truth)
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
    # lazy import: plain evaluation must work without torch installed; only the sweep needs it
    from ai_engine.verify import VerifyConfig, verify_images

    validate_ground_truth(ground_truth)
    root = Path(dataset_root) if dataset_root is not None else Path(report.dataset.root)
    non_ai_issues = [iss for iss in report.issues if iss.source != Source.AI]

    rows: list[dict[str, Any]] = []
    for thresh in thresholds:
        t0 = time.perf_counter()
        images_copy = [im.model_copy(deep=True) for im in report.images]
        ai_issues, _info = verify_images(
            root,
            images_copy,
            report.dataset.class_names,
            config=VerifyConfig(flag_threshold=float(thresh)),
        )
        sweep_sec = round(time.perf_counter() - t0, 4)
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
                "threshold_verification_seconds": sweep_sec,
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

    draw.text((40, 22), "DataLens AI - Benchmark Recall & Precision (Lower Bound) by Issue Type", fill=fg)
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
    ai_sec = timing.get("ai_seconds_per_processed_image")
    ai_sec_str = f"{ai_sec:.4f}s/image" if ai_sec is not None else "N/A (AI disabled or 0 processed)"
    audit_spi = timing.get("total_audit_seconds_per_image")
    audit_spi_str = f"{audit_spi:.4f}s/image" if audit_spi is not None else "N/A"

    lines = [
        "# DataLens AI — Benchmark Evaluation Results",
        "",
        "## Overall Summary",
        "",
        f"- **Injected errors:** {ov['injected']}",
        f"- **Matched planted errors (TP):** {ov['matched']}",
        f"- **Total flagged issues:** {ov['detected']} (unmatched flags: {ov['unmatched_flags']})",
        f"- **Missed planted errors (FN):** {ov['missed']}",
        f"- **Recall (on this injected benchmark):** {ov['recall']:.1%}",
        f"- **Precision against injected errors (lower bound):** {ov['precision_lower_bound']:.1%}",
        f"- **F1 score (on this injected benchmark):** {ov['f1']:.1%}",
        "",
        "## Timing Breakdown",
        "",
        f"- **Total audit processing time (end-to-end pipeline):** {timing['total_audit_seconds']:.2f}s ({audit_spi_str})",
        f"- **AI verification time per processed image:** {ai_sec_str}",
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
                "| `flag_threshold` | Injected | Detected | Matched | Precision (Lower Bound) | Recall | F1 | Threshold Verification (s) |",
                "|---:|---:|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for row in sweep:
            lines.append(
                f"| {row['flag_threshold']:.1f} | {row['injected']} | {row['detected']} | "
                f"{row['matched']} | {row['precision_lower_bound']:.1%} | {row['recall']:.1%} | "
                f"{row['f1']:.1%} | {row['threshold_verification_seconds']:.3f} |"
            )
        lines.append(
            "\n*Note: Any default threshold selected from this table is tuned on this injected benchmark, "
            "not independently validated on a held-out dataset.*"
        )

    lines.extend(
        [
            "",
            "## Methodology & Honest Limitations",
            "",
            "- **Matching rule:** Deterministic maximum-cardinality one-to-one bipartite matching requiring identical `type` and `image_id` "
            "(for box issues, IoU >= 0.30; for duplicate issues, exact normalized pair matching when both sides report the pair, "
            "or fallback match on either image when a side omits the partner).",
            "- **Precision caveat:** Precision against injected errors is a **lower bound**, not an independently verified real-world precision. "
            "COCO128 contains natural annotation mistakes, so unmatched flags are not automatically false positives.",
            "- **COCO128 overlap caveat:** The detector (`fasterrcnn_mobilenet_v3_large_fpn`) is pretrained on COCO, and COCO128 is derived from COCO. "
            "Recall and F1 here reflect this injected COCO128 benchmark only and must not be claimed as unseen-data performance.",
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
    gt_data = validate_ground_truth(
        json.loads(Path(ground_truth_path).read_text(encoding="utf-8"))
    )

    metrics = compute_metrics(report.issues, gt_data, iou_threshold=iou_threshold)
    total_audit_sec = round(float(report.summary.processing_seconds), 4)
    total_audit_spi = (
        round(_safe_div(total_audit_sec, report.summary.total_images), 4)
        if report.summary.total_images > 0
        else None
    )
    ai_spi = (
        round(float(report.model.seconds_per_image), 4)
        if report.model and report.model.seconds_per_image is not None
        else None
    )

    results: dict[str, Any] = {
        "report_path": str(report_path),
        "ground_truth_path": str(ground_truth_path),
        "iou_match_threshold": iou_threshold,
        "timing": {
            "total_audit_seconds": total_audit_sec,
            "total_audit_seconds_per_image": total_audit_spi,
            "ai_seconds_per_processed_image": ai_spi,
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
    parser.add_argument("--report", default="runs/injected/audit_report.json", help="Path to audit_report.json")
    parser.add_argument("--ground-truth", default="benchmarks/ground_truth.json", help="Path to ground_truth.json")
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
