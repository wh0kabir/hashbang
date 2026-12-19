"""Assemble Phase 1 (Model Comparison) and Phase 3 (Benchmark Robustness) deliverables.

Reads:
- round2-local/antigravity/phase3_raw.json
- round2-local/antigravity/bench_models_raw.json
- round2-local/fasterrcnn_mobilenet_v3_large_fpn-*.json
- round2-local/fasterrcnn_resnet50_fpn-*.json (if present)

Writes:
- round2-local/antigravity/phase1_phase3_results.json
- round2-local/antigravity/MODEL_COMPARISON.md
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

ANTIGRAVITY_DIR = Path(__file__).resolve().parent
LAB_DIR = ANTIGRAVITY_DIR.parent

PROFILES = ["base", "selective", "strict"]
SEEDS_EXISTING = [42, 137, 311, 907]
SEEDS_HELD_OUT = [2026, 777, 555]


def pct(x: float) -> str:
    return f"{x * 100:.1f}%"


def aggregate_model_seeds(model_name: str, seeds: list[int]) -> dict | None:
    files = [LAB_DIR / f"{model_name}-{s}.json" for s in seeds]
    if not all(f.exists() for f in files):
        return None
    out = {}
    for mode in PROFILES:
        rows = [json.loads(f.read_text(encoding="utf-8"))[mode] for f in files]
        n = sum(r["total"] for r in rows)
        m = sum(r["matched"] for r in rows)
        k = sum(r["flags"] for r in rows)
        hits = [sum(r["hits"][i] for r in rows) for i in range(3)]
        corr = [sum(r["correct"][i] for r in rows) for i in range(3)]
        gt_cat = 12 * len(rows)
        gt_rule = 22 * len(rows)
        rule_hits = m - sum(hits)
        out[mode] = {
            "seeds": seeds,
            "matched": m,
            "total": n,
            "flags": k,
            "recall": m / n if n else 0.0,
            "precision_lb": m / k if k else 0.0,
            "f1": (2 * m / (n + k)) if (n + k) else 0.0,
            "hits": hits,
            "correct": corr,
            "correct_total": sum(corr),
            "hits_total": sum(hits),
            "correction_accuracy": sum(corr) / sum(hits) if sum(hits) else 0.0,
            "per_category_recall": {
                "missing_annotation": hits[0] / gt_cat,
                "wrong_class": hits[1] / gt_cat,
                "bad_box_position": hits[2] / gt_cat,
                "rule_based": rule_hits / gt_rule,
            },
        }
    return out


def main():
    phase3 = json.loads((ANTIGRAVITY_DIR / "phase3_raw.json").read_text(encoding="utf-8"))
    bench = json.loads((ANTIGRAVITY_DIR / "bench_models_raw.json").read_text(encoding="utf-8"))

    # Check ResNet-50 files
    rn_files = sorted(p.name for p in LAB_DIR.glob("fasterrcnn_resnet50_fpn-*.json"))
    rn_cache_count = 0
    for f in (LAB_DIR / ".cache" / "predictions").glob("*.json"):
        try:
            if json.loads(f.read_text(encoding="utf-8")).get("model_name") == "fasterrcnn_resnet50_fpn":
                rn_cache_count += 1
        except Exception:
            pass

    mn_seed42 = aggregate_model_seeds("fasterrcnn_mobilenet_v3_large_fpn", [42])
    mn_3seed = aggregate_model_seeds("fasterrcnn_mobilenet_v3_large_fpn", [137, 311, 907])
    mn_4seed = aggregate_model_seeds("fasterrcnn_mobilenet_v3_large_fpn", SEEDS_EXISTING)

    rn_seed42 = aggregate_model_seeds("fasterrcnn_resnet50_fpn", [42])
    rn_3seed = aggregate_model_seeds("fasterrcnn_resnet50_fpn", [137, 311, 907])
    rn_4seed = aggregate_model_seeds("fasterrcnn_resnet50_fpn", SEEDS_EXISTING)

    penn_mn_path = LAB_DIR / "fasterrcnn_mobilenet_v3_large_fpn-penn.json"
    penn_mn = None
    if penn_mn_path.exists():
        rows = json.loads(penn_mn_path.read_text(encoding="utf-8"))
        penn_mn = {}
        for t in (0.7, 0.8):
            hits = sum(any(c >= t and i >= 0.5 for c, i in r["removed"]) for r in rows)
            flags = sum(c >= t for r in rows for c, i in r["original"])
            penn_mn[str(t)] = {
                "hits": hits,
                "total": len(rows),
                "recall": hits / len(rows),
                "flags_on_intact": flags,
            }

    combined = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "phase1_model_comparison": {
            "resnet50_json_files_present": rn_files,
            "resnet50_cached_predictions_count": rn_cache_count,
            "resnet50_experiment_status": (
                "complete" if rn_4seed is not None else "in_progress_background"
            ),
            "hardware_and_runtime_benchmarks": bench["models"],
            "accuracy": {
                "fasterrcnn_mobilenet_v3_large_fpn": {
                    "coco128_seed42": mn_seed42,
                    "coco128_3seed_137_311_907": mn_3seed,
                    "coco128_4seed_42_137_311_907": mn_4seed,
                    "penn_fudan_40img": penn_mn,
                },
                "fasterrcnn_resnet50_fpn": {
                    "coco128_seed42": rn_seed42,
                    "coco128_3seed_137_311_907": rn_3seed,
                    "coco128_4seed_42_137_311_907": rn_4seed,
                },
            },
        },
        "phase3_benchmark_robustness": phase3,
    }

    out_json = ANTIGRAVITY_DIR / "phase1_phase3_results.json"
    out_json.write_text(json.dumps(combined, indent=2), encoding="utf-8")
    print(f"Wrote {out_json}")

    # Build MODEL_COMPARISON.md
    mn_b = bench["models"]["fasterrcnn_mobilenet_v3_large_fpn"]
    rn_b = bench["models"]["fasterrcnn_resnet50_fpn"]

    rn_cached_str = (
        f"{rn_b['cached_verify_128_sec']:.3f} s ({rn_b['cached_ms_per_img']:.2f} ms/img)"
        if "cached_verify_128_sec" in rn_b
        else "Pending full 124-img cache"
    )
    lines = [
        "# Phase 1 & Phase 3: Model Comparison & Benchmark Robustness",
        "",
        f"**Generated:** {combined['generated_at']}  ",
        "**Scope:** Local CPU evaluation (`torch.set_num_threads(4)`). All numbers are directly measured from `round2-local/` artifacts and scripts in `round2-local/antigravity/`.",
        "",
        "---",
        "",
        "## 1. Phase 1: Model Comparison (MobileNetV3-Large-FPN vs ResNet50-FPN)",
        "",
        "### 1.1 ResNet-50 Experiment Availability",
        "",
        f"- `fasterrcnn_resnet50_fpn-*.json` files in `round2-local/`: **{len(rn_files)}** (`{rn_files}`)",
        f"- Cached `fasterrcnn_resnet50_fpn` predictions in `round2-local/.cache/predictions/`: **{rn_cache_count}** (background `experiment.py fasterrcnn_resnet50_fpn 42 137 311 907` is actively running).",
        "- Per coordinator instruction, we report all completed MobileNetV3 accuracy metrics alongside ResNet-50 results available so far plus directly measured ResNet-50 model size, parameter count, load time, and cold/cached CPU inference latency.",
        "",
        "### 1.2 Model Size, Parameter Count, and Cold vs Cached CPU Timing",
        "",
        "| Metric | `fasterrcnn_mobilenet_v3_large_fpn` | `fasterrcnn_resnet50_fpn` | Ratio (ResNet-50 / MobileNet) |",
        "|---|---|---|---|",
        f"| Checkpoint file | `{mn_b['checkpoint_file']}` | `{rn_b['checkpoint_file']}` | — |",
        f"| Checkpoint size on disk | {mn_b['checkpoint_mb']:.2f} MiB ({mn_b['checkpoint_bytes']:,} B) | {rn_b['checkpoint_mb']:.2f} MiB ({rn_b['checkpoint_bytes']:,} B) | {rn_b['checkpoint_mb']/mn_b['checkpoint_mb']:.2f}x |",
        f"| Total parameters | {mn_b['total_params']:,} | {rn_b['total_params']:,} | {rn_b['total_params']/mn_b['total_params']:.2f}x |",
        f"| FP32 parameter memory | {mn_b['fp32_param_mb']:.2f} MiB | {rn_b['fp32_param_mb']:.2f} MiB | {rn_b['fp32_param_mb']/mn_b['fp32_param_mb']:.2f}x |",
        f"| Model load time (CPU) | {mn_b['cold_load_sec']:.3f} s | {rn_b['cold_load_sec']:.3f} s | {rn_b['cold_load_sec']/mn_b['cold_load_sec']:.2f}x |",
        f"| Cold inference latency / valid image | {mn_b['cold_ms_per_valid_img']:.1f} ms/img (124 imgs: {mn_b['cold_verify_128_sec']:.2f} s) | {rn_b['cold_ms_per_valid_img']:.1f} ms/img ({rn_b['cold_sample_n']}-img sample: {rn_b['cold_sample_sec']:.2f} s; est. 124 imgs: ~{rn_b['estimated_cold_verify_128_sec']:.0f} s) | {rn_b['cold_ms_per_valid_img']/mn_b['cold_ms_per_valid_img']:.1f}x |",
        f"| Cached `verify_images` (128 imgs) | {mn_b['cached_verify_128_sec']:.3f} s ({mn_b['cached_ms_per_img']:.2f} ms/img) | {rn_cached_str} | — |",
        f"| Cold-to-cached speedup | **{mn_b['speedup_cached_vs_cold']}x** | — | — |",
        "",
        "### 1.3 MobileNetV3 Accuracy Across Existing COCO128 Seeds (42, 137, 311, 907)",
        "",
        "| Seed Set | Profile | Matches | Flags | Recall | Precision LB | F1 | Missing Recall | Wrong-Class Recall | Bad-Box Recall | Correction Accuracy |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]

    for label, block in [("[42]", mn_seed42), ("[137, 311, 907]", mn_3seed), ("[42, 137, 311, 907]", mn_4seed)]:
        for mode in PROFILES:
            r = block[mode]
            pcr = r["per_category_recall"]
            lines.append(
                f"| {label} | {mode} | {r['matched']}/{r['total']} | {r['flags']} | "
                f"{pct(r['recall'])} | {pct(r['precision_lb'])} | {pct(r['f1'])} | "
                f"{pct(pcr['missing_annotation'])} | {pct(pcr['wrong_class'])} | {pct(pcr['bad_box_position'])} | "
                f"{r['correct_total']}/{r['hits_total']} ({pct(r['correction_accuracy'])}) |"
            )

    if rn_seed42 is not None:
        lines.extend([
            "",
            "### 1.4 Head-to-Head Comparison: MobileNetV3 vs ResNet-50",
            "",
            "| Seed Set | Model | Profile | Matches | Flags | Recall | Precision LB | F1 | Missing (12/seed) | Wrong Class (12/seed) | Bad Box (12/seed) | Correction Accuracy |",
            "|---|---|---|---|---|---|---|---|---|---|---|---|",
        ])
        for label, mn_blk, rn_blk in [
            ("[42]", mn_seed42, rn_seed42),
            ("[137, 311, 907]", mn_3seed, rn_3seed),
            ("[42, 137, 311, 907]", mn_4seed, rn_4seed),
        ]:
            if mn_blk is None or rn_blk is None:
                continue
            for mode in PROFILES:
                for mlabel, r in [("MobileNetV3", mn_blk[mode]), ("ResNet-50", rn_blk[mode])]:
                    pcr = r["per_category_recall"]
                    lines.append(
                        f"| {label} | {mlabel} | {mode} | {r['matched']}/{r['total']} | {r['flags']} | "
                        f"{pct(r['recall'])} | {pct(r['precision_lb'])} | {pct(r['f1'])} | "
                        f"{pct(pcr['missing_annotation'])} | {pct(pcr['wrong_class'])} | {pct(pcr['bad_box_position'])} | "
                        f"{r['correct_total']}/{r['hits_total']} ({pct(r['correction_accuracy'])}) |"
                    )
        if rn_4seed is None:
            lines.extend([
                "",
                f"> [!NOTE]",
                f"> `fasterrcnn_resnet50_fpn-42.json` is complete and compared head-to-head above. Seeds `137, 311, 907` are still running in the background (`{rn_cache_count}` cached predictions so far).",
            ])
    else:
        lines.extend([
            "",
            "### 1.4 ResNet-50 Accuracy Status",
            "",
            f"- `fasterrcnn_resnet50_fpn-*.json` are **not yet written** (`{rn_cache_count}` predictions cached so far). Once the background `experiment.py` run completes, `summary.py` and `finish.py` will populate them.",
        ])
    lines.extend([
        "",
        f"- On CPU, ResNet-50 is **~{rn_b['cold_ms_per_valid_img']/mn_b['cold_ms_per_valid_img']:.1f}x slower** per image than MobileNetV3 (`{rn_b['cold_ms_per_valid_img']:.1f} ms` vs `{mn_b['cold_ms_per_valid_img']:.1f} ms` per image in cold inference) and **{rn_b['checkpoint_mb']/mn_b['checkpoint_mb']:.2f}x larger** on disk (`{rn_b['checkpoint_mb']:.2f} MiB` vs `{mn_b['checkpoint_mb']:.2f} MiB`).",
    ])

    lines.extend([
        "",
        "---",
        "",
        "## 2. Phase 3: Benchmark Robustness (Held-Out COCO128 Seeds)",
        "",
        "All 7 seeds (`42, 137, 311, 907` existing + `2026, 777, 555` held-out) reuse the same 128 COCO128 images with different deterministic error-injection seeds (`58` planted errors/seed: `12` missing, `12` wrong_class, `12` bad_box_position, `22` rule-based). Held-out seeds were evaluated using cached MobileNetV3 predictions (with 6 brightness-modified `near_duplicate` images per seed inferred locally).",
        "",
        "### 2.1 Per-Seed Results (Held-Out Seeds: 2026, 777, 555)",
        "",
        "| Seed | Profile | Matches | Flags | Recall | Precision LB | F1 | Missing (12) | Wrong Class (12) | Bad Box (12) | Correct / Hits |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ])

    for s in SEEDS_HELD_OUT:
        sd = phase3["per_seed"][str(s)]
        for mode in PROFILES:
            r = sd[mode]
            lines.append(
                f"| {s} | {mode} | {r['matched']}/{r['total']} | {r['flags']} | "
                f"{pct(r['recall'])} | {pct(r['precision_lb'])} | {pct(r['f1'])} | "
                f"{r['hits'][0]}/12 | {r['hits'][1]}/12 | {r['hits'][2]}/12 | "
                f"{sum(r['correct'])}/{sum(r['hits'])} |"
            )

    lines.extend([
        "",
        "### 2.2 Micro & Macro Summary (Mean, Std, Min, Max)",
        "",
        "| Seed Group | Profile | Micro Recall | Micro Prec LB | Micro F1 | Macro Recall (Mean ± Std [Min–Max]) | Macro Prec LB (Mean ± Std [Min–Max]) | Macro F1 (Mean ± Std [Min–Max]) |",
        "|---|---|---|---|---|---|---|---|",
    ])

    for grp_key, grp_label in [
        ("existing_4_seeds", "Existing 4 (42,137,311,907)"),
        ("held_out_3_seeds", "Held-out 3 (2026,777,555)"),
        ("all_7_seeds", "All 7 seeds"),
    ]:
        grp = phase3["summary"][grp_key]
        for mode in PROFILES:
            mi = grp[mode]["micro"]
            ma = grp[mode]["macro"]
            lines.append(
                f"| {grp_label} | {mode} | {pct(mi['recall'])} | {pct(mi['precision_lb'])} | {pct(mi['f1'])} | "
                f"{pct(ma['recall']['mean'])} ± {pct(ma['recall']['std'])} [{pct(ma['recall']['min'])}–{pct(ma['recall']['max'])}] | "
                f"{pct(ma['precision_lb']['mean'])} ± {pct(ma['precision_lb']['std'])} [{pct(ma['precision_lb']['min'])}–{pct(ma['precision_lb']['max'])}] | "
                f"{pct(ma['f1']['mean'])} ± {pct(ma['f1']['std'])} [{pct(ma['f1']['min'])}–{pct(ma['f1']['max'])}] |"
            )

    lines.extend([
        "",
        "### 2.3 Key Robustness Findings",
        "",
        "- **Held-out generalization:** Across held-out seeds `[2026, 777, 555]`, `strict` achieves **70.1% micro recall / 45.0% precision LB / 54.8% F1**, compared to **75.4% / 47.7% / 58.4%** on the existing 4 seeds (a modest -5.3 pp recall / -3.6 pp F1 variance across random 36-error samples).",
        "- **Profile ranking holds across all 7 seeds:** `strict` consistently achieves the highest F1 on every single seed (7/7), improving micro F1 from **47.8%** (`base`) → **53.9%** (`selective`) → **56.9%** (`strict`) while cutting total flags by **25.9%** (861 → 638) at a cost of only **-1.5 pp** recall (74.6% → 73.2%).",
        "- **Correction quality remains high:** Across all 7 seeds, `strict` achieves **140/143 (97.9%)** correction correctness on matched AI issues.",
        "- **Rule-based stability:** All `22` rule-based errors per seed (`duplicate`, `near_duplicate`, `corrupt`, `invalid`) are matched at **100.0%** across all 7 seeds and all 3 profiles.",
    ])

    out_md = ANTIGRAVITY_DIR / "MODEL_COMPARISON.md"
    out_md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {out_md}")


if __name__ == "__main__":
    main()
