"""Phase 3: Benchmark Robustness on held-out COCO128 seeds (2026, 777, 555).

Strictly reads from hashbang/ and round2-local/ without modifying them.
All temporary files and outputs are written inside round2-local/antigravity/.
"""
from __future__ import annotations

import json
import logging
import math
import os
import re
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path

ANTIGRAVITY_DIR = Path(__file__).resolve().parent
LAB_DIR = ANTIGRAVITY_DIR.parent
REPO_DIR = LAB_DIR.parent / "hashbang"

os.environ["TORCH_HOME"] = str(LAB_DIR / "torch")
sys.path.insert(0, str(REPO_DIR))

import torch

torch.set_num_threads(4)

from ai_engine.detector import ObjectDetector
from ai_engine.verify import verify_images
from backend.pipeline import _dedupe, run_audit
from benchmarks.evaluate import match_issues_to_ground_truth
from shared.schema import BBox

logging.disable(logging.WARNING)

HELD_OUT_SEEDS = [2026, 777, 555]
EXISTING_SEEDS = [42, 137, 311, 907]

PROFILES = [
    ("base", {}),
    ("selective", {"bad_box_position": 0.85, "wrong_class": 0.8}),
    ("strict", dict.fromkeys(["missing_annotation", "wrong_class", "bad_box_position"], 0.8)),
]


def score_issues(issues, gt, names) -> dict:
    m = match_issues_to_ground_truth(issues, gt)
    n_matched = len(m.matched_pairs)
    correct = [0, 0, 0]
    hits = [0, 0, 0]
    for i, j in m.matched_pairs:
        a, b = issues[i], gt[j]
        if b["type"] == "bad_box_position":
            orig = BBox(**dict(zip(("x1", "y1", "x2", "y2"), b["original_box"])))
            hits[2] += 1
            correct[2] += int(a.suggested_bbox.iou(orig) >= 0.5)
        elif b["type"] in ("wrong_class", "missing_annotation"):
            k = int(b["type"] == "wrong_class")
            hits[k] += 1
            correct[k] += int(
                names[int(re.search(r"class (\d+)", b["detail"])[1])]
                == (a.suggested_class or a.class_name)
            )
    gt_counts = {"missing_annotation": 0, "wrong_class": 0, "bad_box_position": 0, "rule_based": 0}
    for g in gt:
        t = g["type"]
        if t in gt_counts:
            gt_counts[t] += 1
        else:
            gt_counts["rule_based"] += 1
    rule_hits = n_matched - sum(hits)
    return {
        "flags": len(issues),
        "matched": n_matched,
        "total": len(gt),
        "hits": hits,
        "correct": correct,
        "rule_hits": rule_hits,
        "gt_counts": gt_counts,
        "recall": n_matched / len(gt) if len(gt) else 0.0,
        "precision_lb": n_matched / len(issues) if len(issues) else 0.0,
        "f1": (2 * n_matched / (len(gt) + len(issues))) if (len(gt) + len(issues)) else 0.0,
    }


def eval_seed(model: ObjectDetector, seed: int, tmp_dir: Path) -> dict:
    root = tmp_dir / f"seed{seed}"
    truth = tmp_dir / f"truth{seed}.json"
    if not root.exists():
        subprocess.run(
            [
                sys.executable,
                "-B",
                "-m",
                "benchmarks.inject_errors",
                "--src",
                str(REPO_DIR / "datasets/coco128"),
                "--dst",
                str(root),
                "--truth",
                str(truth),
                "--seed",
                str(seed),
            ],
            cwd=REPO_DIR,
            check=True,
            stdout=subprocess.DEVNULL,
        )
    gt = json.loads(truth.read_text(encoding="utf-8"))
    report = run_audit(root, use_ai=False)
    names = report.dataset.class_names
    t0 = time.time()
    ai, _ = verify_images(root, report.images, names, detector=model)
    elapsed = round(time.time() - t0, 3)

    scores = {}
    for mode, cut in PROFILES:
        flags = _dedupe(
            report.issues + [i for i in ai if i.confidence >= cut.get(i.type.value, 0)]
        )
        scores[mode] = score_issues(flags, gt, names)
    scores["_elapsed_sec"] = elapsed
    return scores


def summarize_seeds(seed_scores: dict[int, dict]) -> dict:
    out = {}
    for mode, _ in PROFILES:
        rows = [seed_scores[s][mode] for s in seed_scores]
        recalls = [r["recall"] for r in rows]
        precs = [r["precision_lb"] for r in rows]
        f1s = [r["f1"] for r in rows]
        flags_list = [r["flags"] for r in rows]
        matched_list = [r["matched"] for r in rows]

        tot_n = sum(r["total"] for r in rows)
        tot_m = sum(r["matched"] for r in rows)
        tot_k = sum(r["flags"] for r in rows)
        tot_hits = [sum(r["hits"][idx] for r in rows) for idx in range(3)]
        tot_corr = [sum(r["correct"][idx] for r in rows) for idx in range(3)]
        tot_gt_cats = [
            sum(r.get("gt_counts", {}).get(k, 12) for r in rows)
            for k in ("missing_annotation", "wrong_class", "bad_box_position")
        ]
        tot_rule_hits = sum(r.get("rule_hits", r["matched"] - sum(r["hits"])) for r in rows)
        tot_rule_gt = sum(r.get("gt_counts", {}).get("rule_based", 22) for r in rows)

        def stats_dict(vals):
            return {
                "mean": statistics.mean(vals),
                "std": statistics.stdev(vals) if len(vals) > 1 else 0.0,
                "min": min(vals),
                "max": max(vals),
            }

        out[mode] = {
            "n_seeds": len(rows),
            "micro": {
                "matched": tot_m,
                "total": tot_n,
                "flags": tot_k,
                "recall": tot_m / tot_n if tot_n else 0.0,
                "precision_lb": tot_m / tot_k if tot_k else 0.0,
                "f1": 2 * tot_m / (tot_n + tot_k) if (tot_n + tot_k) else 0.0,
                "hits": tot_hits,
                "correct": tot_corr,
                "correct_total": sum(tot_corr),
                "hits_total": sum(tot_hits),
                "per_category_recall": {
                    "missing_annotation": tot_hits[0] / tot_gt_cats[0] if tot_gt_cats[0] else 0.0,
                    "wrong_class": tot_hits[1] / tot_gt_cats[1] if tot_gt_cats[1] else 0.0,
                    "bad_box_position": tot_hits[2] / tot_gt_cats[2] if tot_gt_cats[2] else 0.0,
                    "rule_based": tot_rule_hits / tot_rule_gt if tot_rule_gt else 0.0,
                },
            },
            "macro": {
                "recall": stats_dict(recalls),
                "precision_lb": stats_dict(precs),
                "f1": stats_dict(f1s),
                "flags": stats_dict(flags_list),
                "matched": stats_dict(matched_list),
            },
        }
    return out


def main():
    tmp_dir = ANTIGRAVITY_DIR / "tmp_phase3"
    cache_copy = tmp_dir / "cache_predictions"
    if tmp_dir.exists():
        shutil.rmtree(tmp_dir)
    cache_copy.mkdir(parents=True, exist_ok=True)

    # Copy existing cached predictions into antigravity tmp cache so round2-local/.cache is untouched
    src_cache = LAB_DIR / ".cache" / "predictions"
    for f in src_cache.glob("*.json"):
        shutil.copy2(f, cache_copy / f.name)

    model = ObjectDetector(
        model_name="fasterrcnn_mobilenet_v3_large_fpn",
        cache_dir=cache_copy,
    )

    held_out_scores = {}
    for seed in HELD_OUT_SEEDS:
        print(f"Evaluating held-out seed {seed}...", flush=True)
        held_out_scores[seed] = eval_seed(model, seed, tmp_dir)
        print(f"  seed {seed} done in {held_out_scores[seed]['_elapsed_sec']}s", flush=True)

    # Load existing 4 seeds from round2-local/
    existing_scores = {}
    for seed in EXISTING_SEEDS:
        raw = json.loads((LAB_DIR / f"fasterrcnn_mobilenet_v3_large_fpn-{seed}.json").read_text(encoding="utf-8"))
        for mode, _ in PROFILES:
            r = raw[mode]
            r["recall"] = r["matched"] / r["total"]
            r["precision_lb"] = r["matched"] / r["flags"]
            r["f1"] = 2 * r["matched"] / (r["total"] + r["flags"])
            r["rule_hits"] = r["matched"] - sum(r["hits"])
            r["gt_counts"] = {"missing_annotation": 12, "wrong_class": 12, "bad_box_position": 12, "rule_based": 22}
        existing_scores[seed] = raw

    all_scores = {**existing_scores, **held_out_scores}

    result = {
        "model": "fasterrcnn_mobilenet_v3_large_fpn",
        "held_out_seeds": HELD_OUT_SEEDS,
        "existing_seeds": EXISTING_SEEDS,
        "per_seed": {str(k): v for k, v in all_scores.items()},
        "summary": {
            "held_out_3_seeds": summarize_seeds(held_out_scores),
            "existing_4_seeds": summarize_seeds(existing_scores),
            "all_7_seeds": summarize_seeds(all_scores),
        },
    }

    out_path = ANTIGRAVITY_DIR / "phase3_raw.json"
    out_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"Wrote {out_path}")

    # Clean up temporary seed directories and copied cache
    shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
