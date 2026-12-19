"""Benchmark model size, parameter count, and cold vs cached CPU time.

Strictly reads from hashbang/ and round2-local/ without modifying them.
"""
from __future__ import annotations

import json
import logging
import os
import shutil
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
from backend.pipeline import run_audit

logging.disable(logging.WARNING)


def get_model_stats(model_name: str, ckpt_glob: str) -> dict:
    ckpts = list((LAB_DIR / "torch" / "hub" / "checkpoints").glob(ckpt_glob))
    ckpt_bytes = ckpts[0].stat().st_size if ckpts else 0

    t0 = time.perf_counter()
    det = ObjectDetector(model_name=model_name, cache_dir=ANTIGRAVITY_DIR / "tmp_bench_unused")
    nn_mod = det._ensure_model()
    load_sec = time.perf_counter() - t0

    total_params = sum(p.numel() for p in nn_mod.parameters())
    trainable_params = sum(p.numel() for p in nn_mod.parameters() if p.requires_grad)
    return {
        "model_name": model_name,
        "checkpoint_file": ckpts[0].name if ckpts else None,
        "checkpoint_bytes": ckpt_bytes,
        "checkpoint_mb": round(ckpt_bytes / (1024 * 1024), 2),
        "total_params": total_params,
        "trainable_params": trainable_params,
        "fp32_param_mb": round(total_params * 4 / (1024 * 1024), 2),
        "model_load_sec": round(load_sec, 3),
    }


def main():
    root = REPO_DIR / "datasets/coco128_injected"
    report = run_audit(root, use_ai=False)
    names = report.dataset.class_names

    tmp_cache = ANTIGRAVITY_DIR / "tmp_bench_cache"
    if tmp_cache.exists():
        shutil.rmtree(tmp_cache)
    tmp_cache.mkdir(parents=True, exist_ok=True)

    results = {"models": {}}

    # 1. Model stats
    for mname, glob_pat in [
        ("fasterrcnn_mobilenet_v3_large_fpn", "fasterrcnn_mobilenet*.pth"),
        ("fasterrcnn_resnet50_fpn", "fasterrcnn_resnet50*.pth"),
    ]:
        print(f"Stats for {mname}...", flush=True)
        results["models"][mname] = get_model_stats(mname, glob_pat)

    # 2. MobileNet cold (full 128 images) vs cached (full 128 images)
    mn_cold_cache = tmp_cache / "mn_cold"
    mn_cold_cache.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    mn_det = ObjectDetector(model_name="fasterrcnn_mobilenet_v3_large_fpn", cache_dir=mn_cold_cache)
    mn_det._ensure_model()
    mn_load_sec = time.perf_counter() - t0

    t1 = time.perf_counter()
    verify_images(root, report.images, names, detector=mn_det)
    mn_cold_infer_sec = time.perf_counter() - t1

    t2 = time.perf_counter()
    verify_images(root, report.images, names, detector=mn_det)
    mn_cached_sec = time.perf_counter() - t2

    results["models"]["fasterrcnn_mobilenet_v3_large_fpn"].update({
        "cold_load_sec": round(mn_load_sec, 3),
        "cold_verify_128_sec": round(mn_cold_infer_sec, 3),
        "cold_total_sec": round(mn_load_sec + mn_cold_infer_sec, 3),
        "cold_ms_per_valid_img": round((mn_cold_infer_sec / 124) * 1000, 1),
        "cached_verify_128_sec": round(mn_cached_sec, 3),
        "cached_ms_per_img": round((mn_cached_sec / 128) * 1000, 2),
        "speedup_cached_vs_cold": round(mn_cold_infer_sec / mn_cached_sec, 1) if mn_cached_sec > 0 else None,
    })

    # 3. ResNet-50 cold sample (5 valid images) + cached (using read-only copy of round2-local/.cache/predictions if complete)
    rn_cold_cache = tmp_cache / "rn_cold"
    rn_cold_cache.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    rn_det = ObjectDetector(model_name="fasterrcnn_resnet50_fpn", cache_dir=rn_cold_cache)
    rn_det._ensure_model()
    rn_load_sec = time.perf_counter() - t0

    valid_imgs = [im for im in report.images if im.width and im.height][:3]
    t1 = time.perf_counter()
    verify_images(root, valid_imgs, names, detector=rn_det)
    rn_5_sec = time.perf_counter() - t1
    rn_ms_per_img = (rn_5_sec / len(valid_imgs)) * 1000

    results["models"]["fasterrcnn_resnet50_fpn"].update({
        "cold_load_sec": round(rn_load_sec, 3),
        "cold_sample_n": len(valid_imgs),
        "cold_sample_sec": round(rn_5_sec, 3),
        "cold_ms_per_valid_img": round(rn_ms_per_img, 1),
        "estimated_cold_verify_128_sec": round((rn_ms_per_img / 1000) * 124, 1),
    })

    # Check if ResNet-50 cached predictions for all 124 valid images exist in round2-local/.cache/predictions
    rn_cached_copy = tmp_cache / "rn_cached_copy"
    rn_cached_copy.mkdir(parents=True, exist_ok=True)
    src_cache = LAB_DIR / ".cache" / "predictions"
    rn_count = 0
    for f in src_cache.glob("*.json"):
        try:
            if json.loads(f.read_text(encoding="utf-8")).get("model_name") == "fasterrcnn_resnet50_fpn":
                shutil.copy2(f, rn_cached_copy / f.name)
                rn_count += 1
        except Exception:
            pass
    results["models"]["fasterrcnn_resnet50_fpn"]["cached_files_found"] = rn_count
    if rn_count >= 124:
        rn_det_cached = ObjectDetector(model_name="fasterrcnn_resnet50_fpn", cache_dir=rn_cached_copy)
        t2 = time.perf_counter()
        verify_images(root, report.images, names, detector=rn_det_cached)
        rn_cached_sec = time.perf_counter() - t2
        results["models"]["fasterrcnn_resnet50_fpn"].update({
            "cached_verify_128_sec": round(rn_cached_sec, 3),
            "cached_ms_per_img": round((rn_cached_sec / 128) * 1000, 2),
        })

    out_path = ANTIGRAVITY_DIR / "bench_models_raw.json"
    out_path.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"Wrote {out_path}")
    shutil.rmtree(tmp_cache, ignore_errors=True)


if __name__ == "__main__":
    main()
