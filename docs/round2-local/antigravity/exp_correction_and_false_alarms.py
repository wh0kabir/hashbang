"""Phase 2 (False-Alarm Reduction) & Phase 5 (Correction Accuracy) experiments.

Runs strictly in round2-local/antigravity using cached MobileNet predictions
without modifying hashbang/, datalens-ai/, or existing round2-local/ files.
"""
from __future__ import annotations

import json
import logging
import os
import re
import sys
from collections import Counter
from pathlib import Path

LAB_ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = LAB_ROOT / "antigravity"
REPO_ROOT = LAB_ROOT.parent / "hashbang"

sys.path.insert(0, str(REPO_ROOT))
os.environ["TORCH_HOME"] = str(LAB_ROOT / "torch")
logging.disable(logging.WARNING)

from ai_engine.detector import ObjectDetector  # noqa: E402
from ai_engine.verify import VerifyConfig, _compare_image  # noqa: E402
from backend.pipeline import _dedupe, run_audit  # noqa: E402
from benchmarks.evaluate import match_issues_to_ground_truth  # noqa: E402
from shared.schema import BBox, Issue, IssueType, Source  # noqa: E402


def _seed_paths(seed: int) -> tuple[Path, Path]:
    if seed == 42:
        return REPO_ROOT / "datasets/coco128_injected", REPO_ROOT / "benchmarks/ground_truth.json"
    return LAB_ROOT / f"seed{seed}", LAB_ROOT / f"truth{seed}.json"


def _load_base_and_cached_detections(seed: int, detector: ObjectDetector):
    root, truth_path = _seed_paths(seed)
    gt = json.loads(truth_path.read_text(encoding="utf-8"))
    base_report = run_audit(root, use_ai=False)
    names = base_report.dataset.class_names
    dets_by_id: dict[str, list[tuple[str, float, BBox]]] = {}
    for im in base_report.images:
        if im.width is None or im.height is None:
            dets_by_id[im.image_id] = []
            continue
        dets_by_id[im.image_id] = detector.detect(root / im.path, class_names=names, min_confidence=0.3)
    return base_report, gt, dets_by_id


def _run_verify_with_config(base_report, dets_by_id, cfg: VerifyConfig) -> list[Issue]:
    names = base_report.dataset.class_names
    class_to_id = {n: i for i, n in enumerate(names)}
    ai_issues: list[Issue] = []
    for im in base_report.images:
        if im.width is None or im.height is None:
            continue
        im_copy = im.model_copy(deep=True)
        ai_issues.extend(_compare_image(im_copy, dets_by_id[im.image_id], class_to_id, cfg))
    return _dedupe(list(base_report.issues) + ai_issues)


def evaluate_correction_accuracy(issues: list[Issue], gt: list[dict], names: list[str]) -> dict:
    match = match_issues_to_ground_truth(issues, gt)
    matched_iss_idx = {i for i, _ in match.matched_pairs}

    stats = {
        "missing_annotation": {"detected": 0, "class_correct": 0, "iou_05": 0, "iou_075": 0, "fully_resolved": 0, "incorrect_suggestion": 0},
        "wrong_class": {"detected": 0, "class_restored": 0, "fully_resolved": 0, "incorrect_suggestion": 0},
        "bad_box_position": {"detected": 0, "iou_improved": 0, "iou_05": 0, "iou_075": 0, "fully_resolved": 0, "incorrect_suggestion": 0},
        "rule_based_matched": 0,
    }

    for iss_idx, gt_idx in match.matched_pairs:
        iss = issues[iss_idx]
        g = gt[gt_idx]
        t = g["type"]

        if t == "missing_annotation":
            s = stats["missing_annotation"]
            s["detected"] += 1
            gt_cid = int(re.search(r"class (\d+)", g["detail"]).group(1))
            gt_cls = names[gt_cid]
            gt_box = BBox(x1=g["box"][0], y1=g["box"][1], x2=g["box"][2], y2=g["box"][3])
            cls_ok = (iss.class_name == gt_cls)
            iou_val = iss.bbox.iou(gt_box) if iss.bbox else 0.0
            if cls_ok:
                s["class_correct"] += 1
            if iou_val >= 0.5:
                s["iou_05"] += 1
            if iou_val >= 0.75:
                s["iou_075"] += 1
            if cls_ok and iou_val >= 0.5:
                s["fully_resolved"] += 1
            else:
                s["incorrect_suggestion"] += 1

        elif t == "wrong_class":
            s = stats["wrong_class"]
            s["detected"] += 1
            m_cls = re.search(r"class (\d+) -> (\d+)", g["detail"])
            gt_orig_cls = names[int(m_cls.group(1))]
            cls_ok = (iss.suggested_class == gt_orig_cls)
            if cls_ok:
                s["class_restored"] += 1
                s["fully_resolved"] += 1
            else:
                s["incorrect_suggestion"] += 1

        elif t == "bad_box_position":
            s = stats["bad_box_position"]
            s["detected"] += 1
            orig = BBox(
                x1=g["original_box"][0], y1=g["original_box"][1],
                x2=g["original_box"][2], y2=g["original_box"][3],
            )
            corrupted = BBox(
                x1=g["box"][0], y1=g["box"][1],
                x2=g["box"][2], y2=g["box"][3],
            )
            before_iou = corrupted.iou(orig)
            after_iou = iss.suggested_bbox.iou(orig) if iss.suggested_bbox else 0.0
            if after_iou > before_iou:
                s["iou_improved"] += 1
            if after_iou >= 0.5:
                s["iou_05"] += 1
            if after_iou >= 0.75:
                s["iou_075"] += 1
            if after_iou >= 0.5:
                s["fully_resolved"] += 1
            else:
                s["incorrect_suggestion"] += 1
        else:
            stats["rule_based_matched"] += 1

    # Potentially harmful corrections: unmatched AI wrong_class or bad_box_position
    # (which would alter an intact human annotation if auto-applied without review).
    unmatched_ai_altering = [
        issues[i] for i in match.unmatched_issue_indices
        if issues[i].source == Source.AI
        and issues[i].type in (IssueType.WRONG_CLASS, IssueType.BAD_BOX_POSITION)
    ]
    unmatched_ai_missing = [
        issues[i] for i in match.unmatched_issue_indices
        if issues[i].source == Source.AI and issues[i].type == IssueType.MISSING_ANNOTATION
    ]

    ai_detected = (
        stats["missing_annotation"]["detected"]
        + stats["wrong_class"]["detected"]
        + stats["bad_box_position"]["detected"]
    )
    ai_fully_resolved = (
        stats["missing_annotation"]["fully_resolved"]
        + stats["wrong_class"]["fully_resolved"]
        + stats["bad_box_position"]["fully_resolved"]
    )
    ai_incorrect = (
        stats["missing_annotation"]["incorrect_suggestion"]
        + stats["wrong_class"]["incorrect_suggestion"]
        + stats["bad_box_position"]["incorrect_suggestion"]
    )

    return {
        "total_planted": len(gt),
        "total_matched": len(match.matched_pairs),
        "total_flags": len(issues),
        "unmatched_flags": len(match.unmatched_issue_indices),
        "ai_matched": ai_detected,
        "ai_fully_resolved": ai_fully_resolved,
        "ai_incorrect_suggestion": ai_incorrect,
        "unresolved_planted": len(gt) - len(match.matched_pairs) + ai_incorrect,
        "potentially_harmful_unmatched_alterations": len(unmatched_ai_altering),
        "unmatched_ai_missing_additions": len(unmatched_ai_missing),
        "per_category": stats,
    }


def analyze_unmatched_seed42(issues: list[Issue], gt: list[dict], base_report) -> dict:
    match = match_issues_to_ground_truth(issues, gt)
    img_map = {im.image_id: im for im in base_report.images}
    gt_imgs = {g["image_id"] for g in gt}

    by_type = Counter()
    by_conf_bucket = Counter()
    missing_small = 0
    missing_cross_overlap = 0
    missing_high_conf_natural_candidate = 0
    bad_box_borderline_035_050 = 0
    bad_box_crowded_010_035 = 0
    wrong_class_pairs = Counter()

    for idx in match.unmatched_issue_indices:
        iss = issues[idx]
        by_type[iss.type.value] += 1
        c = iss.confidence or 0.0
        if iss.source == Source.AI:
            if c >= 0.9:
                by_conf_bucket["0.90-1.00"] += 1
            elif c >= 0.8:
                by_conf_bucket["0.80-0.90"] += 1
            elif c >= 0.75:
                by_conf_bucket["0.75-0.80"] += 1
            else:
                by_conf_bucket["0.70-0.75"] += 1

        im = img_map.get(iss.image_id)
        if iss.type == IssueType.MISSING_ANNOTATION and iss.bbox is not None and im is not None:
            if iss.bbox.area < 0.01:
                missing_small += 1
            max_other_iou = max((iss.bbox.iou(a.bbox) for a in im.annotations), default=0.0)
            if 0.1 <= max_other_iou < 0.5:
                missing_cross_overlap += 1
            if c >= 0.85 and max_other_iou < 0.1:
                missing_high_conf_natural_candidate += 1
        elif iss.type == IssueType.WRONG_CLASS:
            wrong_class_pairs[f"{iss.class_name}->{iss.suggested_class}"] += 1
        elif iss.type == IssueType.BAD_BOX_POSITION and iss.bbox is not None and iss.suggested_bbox is not None:
            iou_v = iss.bbox.iou(iss.suggested_bbox)
            if iou_v >= 0.35:
                bad_box_borderline_035_050 += 1
            else:
                bad_box_crowded_010_035 += 1

    return {
        "total_unmatched": len(match.unmatched_issue_indices),
        "by_type": dict(by_type),
        "ai_confidence_buckets": dict(by_conf_bucket),
        "missing_small_area_lt_001": missing_small,
        "missing_cross_class_overlap_01_05": missing_cross_overlap,
        "missing_high_conf_ge_085_isolated": missing_high_conf_natural_candidate,
        "bad_box_borderline_iou_035_050": bad_box_borderline_035_050,
        "bad_box_low_iou_010_035": bad_box_crowded_010_035,
        "top_wrong_class_pairs": wrong_class_pairs.most_common(10),
        "on_untouched_images": sum(1 for idx in match.unmatched_issue_indices if issues[idx].image_id not in gt_imgs),
    }


def apply_filter_strategy(issues: list[Issue], strategy: str) -> list[Issue]:
    if strategy == "baseline":
        return issues
    if strategy == "selective_80_85":
        cuts = {"missing_annotation": 0.70, "wrong_class": 0.80, "bad_box_position": 0.85}
        return [i for i in issues if i.source == Source.RULES or (i.confidence or 0.0) >= cuts.get(i.type.value, 0.0)]
    if strategy == "strict_80":
        return [i for i in issues if i.source == Source.RULES or (i.confidence or 0.0) >= 0.80]
    if strategy == "calibrated_75_80_85":
        cuts = {"missing_annotation": 0.75, "wrong_class": 0.80, "bad_box_position": 0.85}
        return [i for i in issues if i.source == Source.RULES or (i.confidence or 0.0) >= cuts.get(i.type.value, 0.0)]
    if strategy == "small_obj_suppressed":
        out = []
        for i in issues:
            if i.source == Source.AI and i.type == IssueType.MISSING_ANNOTATION and i.bbox is not None:
                if i.bbox.area < 0.005 and (i.confidence or 0.0) < 0.85:
                    continue
            out.append(i)
        return out
    raise ValueError(strategy)


def main() -> None:
    det = ObjectDetector(
        model_name="fasterrcnn_mobilenet_v3_large_fpn",
        cache_dir=LAB_ROOT / ".cache/predictions",
    )

    seeds = [42, 137, 311, 907]
    loaded = {s: _load_base_and_cached_detections(s, det) for s in seeds}

    # 1. Phase 5: Correction Accuracy across seeds 42 and [137, 311, 907]
    correction_results = {}
    for s in seeds:
        base_r, gt, dets = loaded[s]
        issues = _run_verify_with_config(base_r, dets, VerifyConfig())
        correction_results[str(s)] = evaluate_correction_accuracy(issues, gt, base_r.dataset.class_names)

    # 2. Phase 2: Analyze the 71 unmatched flags on Seed 42
    base_42, gt_42, dets_42 = loaded[42]
    issues_42 = _run_verify_with_config(base_42, dets_42, VerifyConfig())
    unmatched_42 = analyze_unmatched_seed42(issues_42, gt_42, base_42)

    # 3. Phase 2: Ablation of False-Alarm Reduction Strategies on Seed 42 and [137, 311, 907]
    ablation = {}
    for strat in ("baseline", "selective_80_85", "strict_80", "calibrated_75_80_85", "small_obj_suppressed"):
        row_42 = evaluate_correction_accuracy(apply_filter_strategy(issues_42, strat), gt_42, base_42.dataset.class_names)
        agg = {"planted": 0, "matched": 0, "flags": 0, "ai_resolved": 0, "ai_matched": 0, "harmful": 0}
        for s in (137, 311, 907):
            br, g, d = loaded[s]
            iss = apply_filter_strategy(_run_verify_with_config(br, d, VerifyConfig()), strat)
            ev = evaluate_correction_accuracy(iss, g, br.dataset.class_names)
            agg["planted"] += ev["total_planted"]
            agg["matched"] += ev["total_matched"]
            agg["flags"] += ev["total_flags"]
            agg["ai_resolved"] += ev["ai_fully_resolved"]
            agg["ai_matched"] += ev["ai_matched"]
            agg["harmful"] += ev["potentially_harmful_unmatched_alterations"]
        ablation[strat] = {"seed_42": row_42, "seeds_137_311_907": agg}

    # 4. Adaptive IoU ablation (iou_loose=0.20 instead of 0.10 for bad_box_position)
    issues_42_iou20 = _run_verify_with_config(base_42, dets_42, VerifyConfig(iou_loose=0.20))
    ablation["adaptive_iou_loose_020"] = {
        "seed_42": evaluate_correction_accuracy(issues_42_iou20, gt_42, base_42.dataset.class_names)
    }

    output = {
        "correction_accuracy_by_seed": correction_results,
        "unmatched_flags_analysis_seed42": unmatched_42,
        "false_alarm_ablation": ablation,
    }
    (OUT_DIR / "phase2_phase5_results.json").write_text(json.dumps(output, indent=2), encoding="utf-8")
    print("Seed 42 baseline:", correction_results["42"]["total_matched"], "/", correction_results["42"]["total_planted"], "flags:", correction_results["42"]["total_flags"])
    print("Seed 42 unmatched breakdown:", unmatched_42["by_type"])
    for k, v in ablation.items():
        r = v["seed_42"]
        m, n, f = r["total_matched"], r["total_planted"], r["total_flags"]
        print(f"Strategy {k:22s}: {m}/{n} ({m/n:.1%}), flags={f}, prec_lb={m/f:.1%}, ai_resolved={r['ai_fully_resolved']}/{r['ai_matched']}, harmful={r['potentially_harmful_unmatched_alterations']}")


if __name__ == "__main__":
    main()
