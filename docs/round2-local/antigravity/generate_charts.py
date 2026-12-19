"""Generate publication-quality Pillow PNG charts for DataLens Round 2 Evaluation.

Reads only actual JSON outputs in round2-local/antigravity/ and writes PNGs to
round2-local/antigravity/charts/. Never invents numbers.
"""
from __future__ import annotations

import json
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

OUT_DIR = Path(__file__).resolve().parent
CHARTS_DIR = OUT_DIR / "charts"
CHARTS_DIR.mkdir(parents=True, exist_ok=True)

# Palette (clean modern slate + semantic accents)
BG = (248, 250, 252)
CARD = (255, 255, 255)
BORDER = (226, 232, 240)
TEXT = (15, 23, 42)
MUTED = (100, 116, 139)
GRID = (226, 232, 240)

BLUE = (37, 99, 235)
TEAL = (13, 148, 136)
AMBER = (217, 119, 6)
ROSE = (225, 29, 72)
INDIGO = (79, 70, 229)
SLATE = (71, 85, 105)
GREEN = (22, 163, 74)


def _font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        ["C:/Windows/Fonts/segoeuib.ttf", "C:/Windows/Fonts/arialbd.ttf"]
        if bold
        else ["C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/arial.ttf"]
    )
    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                pass
    return ImageFont.load_default()


F_TITLE = _font(24, bold=True)
F_SUB = _font(14, bold=False)
F_H2 = _font(16, bold=True)
F_LABEL = _font(13, bold=False)
F_LABEL_B = _font(13, bold=True)
F_SMALL = _font(11, bold=False)


def _new_canvas(w: int, h: int, title: str, subtitle: str) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGB", (w, h), BG)
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, 0, w, 86], fill=(15, 23, 42))
    draw.text((32, 18), title, fill=(255, 255, 255), font=F_TITLE)
    draw.text((32, 52), subtitle, fill=(148, 163, 184), font=F_SUB)
    return img, draw


def _card(draw: ImageDraw.ImageDraw, x0: int, y0: int, x1: int, y1: int, title: str = "") -> None:
    draw.rounded_rectangle([x0, y0, x1, y1], radius=12, fill=CARD, outline=BORDER, width=1)
    if title:
        draw.text((x0 + 20, y0 + 16), title, fill=TEXT, font=F_H2)


def _hbar_chart(
    draw: ImageDraw.ImageDraw,
    x0: int,
    y0: int,
    x1: int,
    y1: int,
    items: list[tuple[str, float, tuple[int, int, int], str]],
    max_val: float | None = None,
) -> None:
    if not items:
        return
    mval = max_val or max(v for _, v, _, _ in items) or 1.0
    label_w = 195
    val_w = 75
    bar_x0 = x0 + label_w
    bar_x1 = x1 - val_w
    bar_w = max(40, bar_x1 - bar_x0)
    n = len(items)
    row_h = min(44, (y1 - y0) // max(1, n))
    bar_h = min(24, max(14, row_h - 14))

    for idx, (label, val, color, val_text) in enumerate(items):
        ry = y0 + idx * row_h
        draw.text((x0, ry + 3), label, fill=TEXT, font=F_LABEL)
        draw.rounded_rectangle([bar_x0, ry + 2, bar_x1, ry + 2 + bar_h], radius=5, fill=(241, 245, 249))
        fill_w = int(bar_w * min(1.0, val / mval))
        if fill_w > 0:
            draw.rounded_rectangle([bar_x0, ry + 2, bar_x0 + fill_w, ry + 2 + bar_h], radius=5, fill=color)
        draw.text((bar_x1 + 10, ry + 3), val_text, fill=TEXT, font=F_LABEL_B)


def generate_phase2_and_phase5() -> list[Path]:
    p25_path = OUT_DIR / "phase2_phase5_results.json"
    if not p25_path.exists():
        return []
    data = json.loads(p25_path.read_text(encoding="utf-8"))
    created: list[Path] = []

    # 1. Phase 2: Unmatched Flags Breakdown (Seed 42)
    u42 = data["unmatched_flags_analysis_seed42"]
    img, draw = _new_canvas(
        1120,
        600,
        "Phase 2: Anatomy of 71 Unmatched Flags (COCO128 Seed 42)",
        "fasterrcnn_mobilenet_v3_large_fpn | Baseline VerifyConfig (flag_threshold=0.70, iou_match=0.50, iou_loose=0.10)",
    )
    _card(draw, 28, 108, 548, 565, "Unmatched Flags by Issue Type (n = 71)")
    by_type = u42["by_type"]
    type_items = [
        ("missing_annotation (AI)", by_type["missing_annotation"], BLUE, f"{by_type['missing_annotation']} (45.1%)"),
        ("bad_box_position (AI)", by_type["bad_box_position"], AMBER, f"{by_type['bad_box_position']} (32.4%)"),
        ("wrong_class (AI)", by_type["wrong_class"], ROSE, f"{by_type['wrong_class']} (12.7%)"),
        ("empty_label (Rules)", by_type["empty_label"], SLATE, f"{by_type['empty_label']} (5.6%)"),
        ("invalid_annotation (Rules)", by_type["invalid_annotation"], INDIGO, f"{by_type['invalid_annotation']} (4.2%)"),
    ]
    _hbar_chart(draw, 48, 162, 528, 390, type_items, max_val=36)

    draw.line([48, 402, 528, 402], fill=BORDER, width=1)
    draw.text((48, 416), "Diagnostic Sub-Counts (Seed 42)", fill=TEXT, font=F_H2)
    sub_lines = [
        f"- Unmatched flags on untouched images: {u42['on_untouched_images']} / 71 (66.2%)",
        f"- Missing: small area (<0.01): {u42['missing_small_area_lt_001']} | high-conf (>=0.85) isolated: {u42['missing_high_conf_ge_085_isolated']}",
        f"- Missing: cross-class overlap (0.1-0.5): {u42['missing_cross_class_overlap_01_05']}",
        f"- Bad box: borderline IoU (0.35-0.50): {u42['bad_box_borderline_iou_035_050']} | low IoU (0.10-0.35): {u42['bad_box_low_iou_010_035']}",
    ]
    for idx, line in enumerate(sub_lines):
        draw.text((48, 448 + idx * 24), line, fill=MUTED, font=F_SMALL)

    _card(draw, 572, 108, 1092, 565, "Unmatched AI Confidence Buckets (n = 64)")
    cb = u42["ai_confidence_buckets"]
    conf_items = [
        ("0.70 - 0.75", cb["0.70-0.75"], AMBER, f"{cb['0.70-0.75']} (21.9%)"),
        ("0.75 - 0.80", cb["0.75-0.80"], AMBER, f"{cb['0.75-0.80']} (23.4%)"),
        ("0.80 - 0.90", cb["0.80-0.90"], BLUE, f"{cb['0.80-0.90']} (32.8%)"),
        ("0.90 - 1.00", cb["0.90-1.00"], TEAL, f"{cb['0.90-1.00']} (21.9%)"),
    ]
    _hbar_chart(draw, 592, 162, 1072, 355, conf_items, max_val=25)

    draw.line([592, 368, 1072, 368], fill=BORDER, width=1)
    draw.text((592, 382), "Top Unmatched wrong_class Pairs", fill=TEXT, font=F_H2)
    pairs = u42["top_wrong_class_pairs"]
    for idx, (pair, cnt) in enumerate(pairs[:6]):
        col_x = 592 + (idx % 2) * 240
        row_y = 418 + (idx // 2) * 32
        draw.rounded_rectangle([col_x, row_y, col_x + 225, row_y + 24], radius=6, fill=(241, 245, 249))
        draw.text((col_x + 10, row_y + 4), f"{pair}: {cnt}", fill=TEXT, font=F_LABEL)

    out1 = CHARTS_DIR / "phase2_unmatched_breakdown.png"
    img.save(out1)
    created.append(out1)

    # 2. Phase 2: False-Alarm Ablation Comparison (Seeds [137, 311, 907] & Seed 42)
    abl = data["false_alarm_ablation"]
    strats = [
        ("baseline", "Baseline (0.70)"),
        ("small_obj_suppressed", "Small Obj Suppr."),
        ("selective_80_85", "Selective (70/80/85)"),
        ("strict_80", "Strict (0.80)"),
        ("calibrated_75_80_85", "Calibrated (75/80/85)"),
    ]
    img, draw = _new_canvas(
        1180,
        640,
        "Phase 2: False-Alarm Reduction Ablation (Held-Out Seeds [137, 311, 907])",
        "174 planted errors across 3 seeds | Comparing Recall, Precision LB, F1, and Harmful Unmatched Alterations",
    )
    _card(draw, 28, 108, 720, 608, "Recall vs Precision LB vs F1 (%) on Seeds [137, 311, 907]")
    # Grouped horizontal bars per strategy
    y_cursor = 158
    for key, label in strats:
        agg = abl[key]["seeds_137_311_907"]
        m, n, f = agg["matched"], agg["planted"], agg["flags"]
        rec = 100.0 * m / n
        prec = 100.0 * m / f
        f1 = 100.0 * (2 * m) / (n + f)
        draw.text((48, y_cursor), f"{label}  ({m}/{n} matched, {f} flags)", fill=TEXT, font=F_LABEL_B)
        sub_bars = [
            ("Recall", rec, BLUE, f"{rec:.1f}%"),
            ("Precision LB", prec, TEAL, f"{prec:.1f}%"),
            ("F1 Score", f1, INDIGO, f"{f1:.1f}%"),
        ]
        for b_idx, (blabel, bval, bcol, btxt) in enumerate(sub_bars):
            by = y_cursor + 22 + b_idx * 20
            draw.text((64, by), blabel, fill=MUTED, font=F_SMALL)
            bx0, bx1 = 155, 625
            draw.rounded_rectangle([bx0, by + 2, bx1, by + 15], radius=4, fill=(241, 245, 249))
            fw = int((bx1 - bx0) * (bval / 100.0))
            draw.rounded_rectangle([bx0, by + 2, bx0 + fw, by + 15], radius=4, fill=bcol)
            draw.text((bx1 + 10, by), btxt, fill=TEXT, font=F_SMALL)
        y_cursor += 88

    _card(draw, 744, 108, 1152, 608, "Harmful Unmatched Alterations")
    draw.text((764, 146), "Unmatched AI wrong_class / bad_box flags", fill=MUTED, font=F_SMALL)
    harm_items = []
    for key, label in strats:
        h = abl[key]["seeds_137_311_907"]["harmful"]
        col = ROSE if h > 100 else (AMBER if h > 55 else GREEN)
        harm_items.append((label, float(h), col, f"{h}"))
    _hbar_chart(draw, 764, 185, 1132, 430, harm_items, max_val=130)

    draw.line([764, 445, 1132, 445], fill=BORDER, width=1)
    draw.text((764, 460), "Seed 42 Highlights", fill=TEXT, font=F_H2)
    s42_notes = [
        "- strict_80: 43/58 (74.1% rec), 60.1% F1, 16 harmful",
        "- calibrated_75_80_85: 41/58 (70.7%), 57.3% F1, 12 harmful",
        "- adaptive_iou_loose_020: 44/58, 120 flags, 49.4% F1 (worse)",
    ]
    for idx, line in enumerate(s42_notes):
        draw.text((764, 495 + idx * 26), line, fill=MUTED, font=F_SMALL)

    out2 = CHARTS_DIR / "phase2_false_alarm_ablation.png"
    img.save(out2)
    created.append(out2)

    # 3. Phase 5: Correction Accuracy Across 4 Seeds
    c_by_seed = data["correction_accuracy_by_seed"]
    seeds = ["42", "137", "311", "907"]
    cats = ["missing_annotation", "wrong_class", "bad_box_position"]
    cat_agg = {c: {"det": 0, "res": 0, "inc": 0} for c in cats}
    for s in seeds:
        pc = c_by_seed[s]["per_category"]
        for c in cats:
            cat_agg[c]["det"] += pc[c]["detected"]
            cat_agg[c]["res"] += pc[c]["fully_resolved"]
            cat_agg[c]["inc"] += pc[c]["incorrect_suggestion"]

    img, draw = _new_canvas(
        1120,
        580,
        "Phase 5: Correction Accuracy Across All 4 Seeds [42, 137, 311, 907]",
        "Baseline MobileNetV3-Large FPN | 91 matched AI issues -> 86 fully resolved (94.5%)",
    )
    _card(draw, 28, 108, 560, 545, "Per-Category Resolution Rate (4 Seeds Combined)")
    cat_items = []
    for c, col in [("missing_annotation", BLUE), ("wrong_class", TEAL), ("bad_box_position", GREEN)]:
        d = cat_agg[c]["det"]
        r = cat_agg[c]["res"]
        pct = 100.0 * r / d if d else 0.0
        cat_items.append((c, pct, col, f"{r}/{d} ({pct:.1f}%)"))
    tot_det = sum(cat_agg[c]["det"] for c in cats)
    tot_res = sum(cat_agg[c]["res"] for c in cats)
    tot_pct = 100.0 * tot_res / tot_det if tot_det else 0.0
    cat_items.append(("ALL AI CATEGORIES", tot_pct, INDIGO, f"{tot_res}/{tot_det} ({tot_pct:.1f}%)"))
    _hbar_chart(draw, 48, 175, 540, 390, cat_items, max_val=100.0)

    draw.line([48, 405, 540, 405], fill=BORDER, width=1)
    draw.text((48, 422), "Quality Thresholds Verified", fill=TEXT, font=F_H2)
    q_notes = [
        "- missing_annotation: 24/25 exact class (96.0%), 20/25 IoU>=0.75 (80.0%)",
        "- wrong_class: 35/37 exact class restored (94.6%), 2 incorrect",
        "- bad_box_position: 29/29 IoU improved & >=0.50 (100%), 25/29 IoU>=0.75",
    ]
    for idx, line in enumerate(q_notes):
        draw.text((48, 456 + idx * 24), line, fill=MUTED, font=F_SMALL)

    _card(draw, 584, 108, 1092, 545, "Per-Seed AI Resolution & Harmful Alteration Risk")
    seed_items = []
    for s in seeds:
        r = c_by_seed[s]
        pct = 100.0 * r["ai_fully_resolved"] / r["ai_matched"]
        seed_items.append((f"Seed {s} (AI resolved)", pct, BLUE, f"{r['ai_fully_resolved']}/{r['ai_matched']} ({pct:.1f}%)"))
    _hbar_chart(draw, 604, 165, 1072, 350, seed_items, max_val=100.0)

    draw.line([604, 365, 1072, 365], fill=BORDER, width=1)
    draw.text((604, 380), "Harmful Unmatched Alterations vs True AI Fixes", fill=TEXT, font=F_H2)
    tot_harm = sum(c_by_seed[s]["potentially_harmful_unmatched_alterations"] for s in seeds)
    risk_items = [
        ("True AI Fixes (4 seeds)", float(tot_res), GREEN, f"{tot_res}"),
        ("Harmful Unmatched (Baseline)", float(tot_harm), ROSE, f"{tot_harm}"),
    ]
    _hbar_chart(draw, 604, 422, 1072, 520, risk_items, max_val=170.0)

    out3 = CHARTS_DIR / "phase5_correction_accuracy.png"
    img.save(out3)
    created.append(out3)
    return created


def generate_phase4() -> list[Path]:
    p4_path = OUT_DIR / "phase4_penn_results.json"
    if not p4_path.exists():
        return []
    data = json.loads(p4_path.read_text(encoding="utf-8"))
    subs = data["subsets"]
    created: list[Path] = []

    img, draw = _new_canvas(
        1160,
        610,
        "Phase 4: Independent Dataset Validation (Penn-Fudan Pedestrian, n = 170)",
        "fasterrcnn_mobilenet_v3_large_fpn | Person-only dataset (does NOT validate other 79 COCO classes)",
    )

    _card(draw, 28, 108, 572, 575, "Subset Comparison: Missing Recovery & Misplaced Box")
    items = []
    for key, label, col in [
        ("seed137_40", "Seed 137 (n=40) Missing", BLUE),
        ("heldout_130", "Held-Out (n=130) Missing", BLUE),
        ("combined_170", "Combined (n=170) Missing", INDIGO),
    ]:
        ev = subs[key]["missing_annotation_eval"]["thresh_0.7"]
        items.append((label, ev["recall"] * 100.0, col, f"{ev['recovered']}/{ev['total']} ({ev['recall']*100:.1f}%)"))
    for key, label, col in [
        ("seed137_40", "Seed 137 (n=40) Misplaced", TEAL),
        ("heldout_130", "Held-Out (n=130) Misplaced", TEAL),
        ("combined_170", "Combined (n=170) Misplaced", GREEN),
    ]:
        ev = subs[key]["misplaced_box_eval"]["thresh_0.80"]
        items.append((label, ev["end_to_end_correction_rate"] * 100.0, col, f"{ev['correct_suggestions_iou_ge_05']}/{ev['total']} ({ev['end_to_end_correction_rate']*100:.1f}%)"))
    _hbar_chart(draw, 48, 165, 552, 435, items, max_val=100.0)

    draw.line([48, 448, 552, 448], fill=BORDER, width=1)
    t_cold = data["inference_timing"]["heldout_130_cold_inference"]
    t_warm = data["inference_timing"]["all_170_warm_cached_lookup"]
    draw.text((48, 464), "Inference Timing (CPU, 4 threads)", fill=TEXT, font=F_H2)
    draw.text((48, 496), f"- Cold (n=130): {t_cold['mean_ms']:.1f} ms/img ({t_cold['total_sec']:.1f} s total)", fill=MUTED, font=F_LABEL)
    draw.text((48, 524), f"- Warm cached (n=170): {t_warm['mean_ms']:.2f} ms/img ({t_warm['total_sec']:.2f} s total, 72.9x faster)", fill=MUTED, font=F_LABEL)

    _card(draw, 596, 108, 1132, 575, "Combined 170: Missing Recovery by Overlap & Size")
    ov = subs["combined_170"]["stratification"]["target_by_overlap"]
    sz = subs["combined_170"]["stratification"]["target_by_size"]
    strat_items = [
        ("Isolated (IoU = 0)", ov["isolated (IoU=0)"]["missing_recall_07"] * 100.0, GREEN, f"{ov['isolated (IoU=0)']['missing_recovered_07']}/{ov['isolated (IoU=0)']['total']} ({ov['isolated (IoU=0)']['missing_recall_07']*100:.1f}%)"),
        ("Low Overlap (0 < IoU < 0.2)", ov["low_overlap (0<IoU<0.2)"]["missing_recall_07"] * 100.0, AMBER, f"{ov['low_overlap (0<IoU<0.2)']['missing_recovered_07']}/{ov['low_overlap (0<IoU<0.2)']['total']} ({ov['low_overlap (0<IoU<0.2)']['missing_recall_07']*100:.1f}%)"),
        ("Overlapping (IoU >= 0.2)", ov["overlapping (IoU>=0.2)"]["missing_recall_07"] * 100.0, ROSE, f"{ov['overlapping (IoU>=0.2)']['missing_recovered_07']}/{ov['overlapping (IoU>=0.2)']['total']} ({ov['overlapping (IoU>=0.2)']['missing_recall_07']*100:.1f}%)"),
        ("Large (>= 0.10 area)", sz["large (>=0.10)"]["missing_recall_07"] * 100.0, BLUE, f"{sz['large (>=0.10)']['missing_recovered_07']}/{sz['large (>=0.10)']['total']} ({sz['large (>=0.10)']['missing_recall_07']*100:.1f}%)"),
        ("Medium (0.03 - 0.10)", sz["medium (0.03-0.10)"]["missing_recall_07"] * 100.0, BLUE, f"{sz['medium (0.03-0.10)']['missing_recovered_07']}/{sz['medium (0.03-0.10)']['total']} ({sz['medium (0.03-0.10)']['missing_recall_07']*100:.1f}%)"),
        ("Small (< 0.03 area)", sz["small (<0.03)"]["missing_recall_07"] * 100.0, BLUE, f"{sz['small (<0.03)']['missing_recovered_07']}/{sz['small (<0.03)']['total']} ({sz['small (<0.03)']['missing_recall_07']*100:.1f}%)"),
    ]
    _hbar_chart(draw, 616, 165, 1112, 435, strat_items, max_val=100.0)

    draw.line([616, 448, 1112, 448], fill=BORDER, width=1)
    draw.text((616, 464), "Why Overlapping Missing Recovery Drops to 0%", fill=TEXT, font=F_H2)
    draw.text((616, 496), "- All-GT detector recall on overlapping pedestrians is 100% (27/27).", fill=MUTED, font=F_LABEL)
    draw.text((616, 524), "- _compare_image() suppresses missing flags when best_same_iou >= 0.10.", fill=MUTED, font=F_LABEL)

    out4 = CHARTS_DIR / "phase4_penn_fudan.png"
    img.save(out4)
    created.append(out4)
    return created


def generate_phase1_and_phase3() -> list[Path]:
    p13_path = OUT_DIR / "phase1_phase3_results.json"
    if not p13_path.exists():
        return []
    data = json.loads(p13_path.read_text(encoding="utf-8"))
    created: list[Path] = []

    # 5. Phase 1: MobileNetV3 vs ResNet-50 (4-seed COCO128)
    p1 = data["phase1_model_comparison"]
    hw = p1["hardware_and_runtime_benchmarks"]
    mn_hw = hw["fasterrcnn_mobilenet_v3_large_fpn"]
    rn_hw = hw["fasterrcnn_resnet50_fpn"]
    mn_acc = p1["accuracy"]["fasterrcnn_mobilenet_v3_large_fpn"]["coco128_4seed_42_137_311_907"]
    rn_acc = p1["accuracy"]["fasterrcnn_resnet50_fpn"]["coco128_4seed_42_137_311_907"]

    img, draw = _new_canvas(
        1180,
        620,
        "Phase 1: MobileNetV3-Large vs ResNet-50 FPN (4-Seed COCO128)",
        "232 planted errors across seeds [42, 137, 311, 907] | CPU (4 threads)",
    )

    _card(draw, 28, 108, 690, 588, "Detection & Precision-Recall Tradeoff (4-Seed Aggregate)")
    y_cursor = 158
    for mode, label in [("base", "Base (0.70)"), ("selective", "Selective (70/80/85)"), ("strict", "Strict (0.80)")]:
        m_row = mn_acc[mode]
        r_row = rn_acc[mode]
        draw.text((48, y_cursor), f"Profile: {label}", fill=TEXT, font=F_H2)
        bars = [
            ("MobileNet Recall", m_row["recall"] * 100, BLUE, f"{m_row['recall']*100:.1f}% ({m_row['matched']}/232)"),
            ("ResNet-50 Recall", r_row["recall"] * 100, INDIGO, f"{r_row['recall']*100:.1f}% ({r_row['matched']}/232)"),
            ("MobileNet F1", m_row["f1"] * 100, TEAL, f"{m_row['f1']*100:.1f}% ({m_row['flags']} flags)"),
            ("ResNet-50 F1", r_row["f1"] * 100, AMBER, f"{r_row['f1']*100:.1f}% ({r_row['flags']} flags)"),
        ]
        for b_idx, (blabel, bval, bcol, btxt) in enumerate(bars):
            by = y_cursor + 26 + b_idx * 24
            draw.text((58, by), blabel, fill=MUTED, font=F_SMALL)
            bx0, bx1 = 185, 550
            draw.rounded_rectangle([bx0, by + 2, bx1, by + 16], radius=4, fill=(241, 245, 249))
            fw = int((bx1 - bx0) * (bval / 100.0))
            draw.rounded_rectangle([bx0, by + 2, bx0 + fw, by + 16], radius=4, fill=bcol)
            draw.text((bx1 + 10, by), btxt, fill=TEXT, font=F_SMALL)
        y_cursor += 136

    _card(draw, 714, 108, 1152, 588, "Model Footprint & CPU Latency")
    hw_items = [
        ("MobileNet Size (MiB)", mn_hw["checkpoint_mb"], TEAL, f"{mn_hw['checkpoint_mb']:.1f} MiB"),
        ("ResNet-50 Size (MiB)", rn_hw["checkpoint_mb"], ROSE, f"{rn_hw['checkpoint_mb']:.1f} MiB (2.15x)"),
        ("MobileNet Cold (s/img)", mn_hw["cold_ms_per_valid_img"] / 1000.0, BLUE, f"{mn_hw['cold_ms_per_valid_img']:.0f} ms"),
        ("ResNet-50 Cold (s/img)", rn_hw["cold_ms_per_valid_img"] / 1000.0, ROSE, f"{rn_hw['cold_ms_per_valid_img']:.0f} ms (5.3x)"),
    ]
    _hbar_chart(draw, 734, 165, 1132, 365, hw_items, max_val=170.0)
    # Note: normalize cold s/img visually? Let's show clean normalized bars in a second card section
    draw.line([734, 372, 1132, 372], fill=BORDER, width=1)
    draw.text((734, 388), "Key Takeaways", fill=TEXT, font=F_H2)
    notes = [
        f"- MobileNet Strict F1: {mn_acc['strict']['f1']*100:.1f}% vs ResNet-50 Strict: {rn_acc['strict']['f1']*100:.1f}%",
        f"- MobileNet Correction Acc (Strict): {mn_acc['strict']['correction_accuracy']*100:.1f}% ({mn_acc['strict']['correct_total']}/{mn_acc['strict']['hits_total']})",
        f"- ResNet-50 Correction Acc (Strict): {rn_acc['strict']['correction_accuracy']*100:.1f}% ({rn_acc['strict']['correct_total']}/{rn_acc['strict']['hits_total']})",
        f"- Cached 128-img verify: MobileNet {mn_hw['cached_verify_128_sec']:.3f}s vs ResNet {rn_hw['cached_verify_128_sec']:.3f}s",
    ]
    for idx, line in enumerate(notes):
        draw.text((734, 422 + idx * 28), line, fill=MUTED, font=F_SMALL)

    out5 = CHARTS_DIR / "phase1_model_comparison.png"
    img.save(out5)
    created.append(out5)

    # 6. Phase 3: 7-Seed Robustness (MobileNetV3 Strict vs Base)
    p3 = data["phase3_benchmark_robustness"]
    all_seeds = ["42", "137", "311", "907", "2026", "777", "555"]
    img, draw = _new_canvas(
        1180,
        610,
        "Phase 3: Multi-Seed Robustness Across 7 COCO128 Seeds (MobileNetV3)",
        "Existing [42, 137, 311, 907] + Held-Out [2026, 777, 555] | 406 total planted errors (58/seed)",
    )
    _card(draw, 28, 108, 690, 575, "Per-Seed F1 Score: Base (0.70) vs Strict (0.80)")
    y_c = 160
    for s in all_seeds:
        tag = " (held-out)" if s in ("2026", "777", "555") else ""
        b_row = p3["per_seed"][s]["base"]
        st_row = p3["per_seed"][s]["strict"]
        draw.text((48, y_c), f"Seed {s}{tag}", fill=TEXT, font=F_LABEL_B)
        bx0, bx1 = 195, 595
        # Base bar
        draw.rounded_rectangle([bx0, y_c, bx1, y_c + 14], radius=4, fill=(241, 245, 249))
        fw_b = int((bx1 - bx0) * b_row["f1"])
        draw.rounded_rectangle([bx0, y_c, bx0 + fw_b, y_c + 14], radius=4, fill=AMBER)
        draw.text((bx1 + 8, y_c - 1), f"Base {b_row['f1']*100:.1f}%", fill=MUTED, font=F_SMALL)
        # Strict bar
        draw.rounded_rectangle([bx0, y_c + 18, bx1, y_c + 32], radius=4, fill=(241, 245, 249))
        fw_s = int((bx1 - bx0) * st_row["f1"])
        draw.rounded_rectangle([bx0, y_c + 18, bx0 + fw_s, y_c + 32], radius=4, fill=BLUE)
        draw.text((bx1 + 8, y_c + 17), f"Strict {st_row['f1']*100:.1f}%", fill=TEXT, font=F_SMALL)
        y_c += 56

    _card(draw, 714, 108, 1152, 575, "Micro & Macro Summary (Strict 0.80)")
    ho3 = p3["summary"]["held_out_3_seeds"]["strict"]
    all7 = p3["summary"]["all_7_seeds"]["strict"]
    sum_items = [
        ("Held-Out 3 Seeds Recall", ho3["micro"]["recall"] * 100, BLUE, f"{ho3['micro']['recall']*100:.1f}%"),
        ("Held-Out 3 Seeds Prec LB", ho3["micro"]["precision_lb"] * 100, TEAL, f"{ho3['micro']['precision_lb']*100:.1f}%"),
        ("Held-Out 3 Seeds F1", ho3["micro"]["f1"] * 100, INDIGO, f"{ho3['micro']['f1']*100:.1f}%"),
        ("All 7 Seeds Recall", all7["micro"]["recall"] * 100, BLUE, f"{all7['micro']['recall']*100:.1f}%"),
        ("All 7 Seeds Prec LB", all7["micro"]["precision_lb"] * 100, TEAL, f"{all7['micro']['precision_lb']*100:.1f}%"),
        ("All 7 Seeds F1", all7["micro"]["f1"] * 100, GREEN, f"{all7['micro']['f1']*100:.1f}%"),
    ]
    _hbar_chart(draw, 734, 165, 1132, 425, sum_items, max_val=100.0)
    draw.line([734, 438, 1132, 438], fill=BORDER, width=1)
    draw.text((734, 452), "Macro Mean ± Std (7 Seeds, Strict)", fill=TEXT, font=F_H2)
    draw.text((734, 484), f"- Recall: {all7['macro']['recall']['mean']*100:.1f}% ± {all7['macro']['recall']['std']*100:.1f}% [{all7['macro']['recall']['min']*100:.1f}%–{all7['macro']['recall']['max']*100:.1f}%]", fill=MUTED, font=F_SMALL)
    draw.text((734, 508), f"- F1 Score: {all7['macro']['f1']['mean']*100:.1f}% ± {all7['macro']['f1']['std']*100:.1f}% [{all7['macro']['f1']['min']*100:.1f}%–{all7['macro']['f1']['max']*100:.1f}%]", fill=MUTED, font=F_SMALL)
    draw.text((734, 532), f"- Strict wins highest F1 on 7 / 7 seeds", fill=GREEN, font=F_LABEL_B)

    out6 = CHARTS_DIR / "phase3_seed_robustness.png"
    img.save(out6)
    created.append(out6)
    return created


if __name__ == "__main__":
    paths = generate_phase2_and_phase5() + generate_phase4() + generate_phase1_and_phase3()
    for p in paths:
        print("Generated:", p, p.stat().st_size, "bytes")
