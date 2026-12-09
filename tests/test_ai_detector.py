"""Unit tests for ai_engine.detector (no model download required)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
import torch
from PIL import Image

from ai_engine.detector import (
    ObjectDetector,
    map_coco_label,
    normalize_xyxy_box,
)


def _make_rgb_image(path: Path, color: tuple[int, int, int] = (120, 80, 40), size: tuple[int, int] = (100, 80)) -> None:
    img = Image.new("RGB", size, color=color)
    img.save(path, format="PNG")


def test_map_coco_label_by_name_with_na_gaps():
    # TorchVision COCO categories have __background__ at 0 and "N/A" gaps.
    tv_categories = ["__background__", "person", "N/A", "car", "bowl"]
    yolo_classes = ["bowl", "person"]  # different numeric indices!

    assert map_coco_label(0, tv_categories, yolo_classes) is None
    assert map_coco_label(1, tv_categories, yolo_classes) == "person"
    assert map_coco_label(2, tv_categories, yolo_classes) is None
    assert map_coco_label(3, tv_categories, yolo_classes) is None  # not in yolo_classes
    assert map_coco_label(4, tv_categories, yolo_classes) == "bowl"
    assert map_coco_label(99, tv_categories, yolo_classes) is None
    assert map_coco_label(-1, tv_categories, yolo_classes) is None


def test_normalize_xyxy_box_clamping_and_validation():
    box = normalize_xyxy_box(-10.0, 20.0, 120.0, 60.0, width=100, height=80)
    assert box is not None
    assert box.x1 == 0.0
    assert abs(box.y1 - 0.25) < 1e-6
    assert box.x2 == 1.0
    assert abs(box.y2 - 0.75) < 1e-6
    assert box.is_valid()

    # Zero-area or invalid dimensions return None
    assert normalize_xyxy_box(10.0, 10.0, 10.0, 50.0, width=100, height=80) is None
    assert normalize_xyxy_box(10.0, 10.0, 50.0, 50.0, width=0, height=80) is None


def test_detector_cache_hit_invalidation_and_corrupt_recovery(tmp_path: Path):
    img_path = tmp_path / "sample.png"
    _make_rgb_image(img_path, color=(10, 20, 30), size=(100, 100))

    cache_dir = tmp_path / "cache"
    det = ObjectDetector(device="cpu", cache_dir=cache_dir, store_threshold=0.3)
    det.categories = ["__background__", "person", "N/A", "bowl"]

    call_count = 0

    class FakeModel:
        def __call__(self, tensors):
            nonlocal call_count
            call_count += 1
            return [
                {
                    "boxes": torch.tensor([[10.0, 20.0, 50.0, 60.0], [60.0, 60.0, 90.0, 90.0]]),
                    "scores": torch.tensor([0.85, 0.45]),
                    "labels": torch.tensor([1, 3]),  # person (0.85), bowl (0.45)
                }
            ]

    det._model = FakeModel()

    # 1. Cold run invokes model and writes cache
    res1 = det.detect(img_path, class_names=["bowl", "person"], min_confidence=0.3)
    assert call_count == 1
    assert len(res1) == 2
    assert res1[0][0] == "person"
    assert abs(res1[0][1] - 0.85) < 1e-6
    assert abs(res1[0][2].x1 - 0.1) < 1e-6

    # 2. Cached run with higher threshold filters in-memory without calling model
    res2 = det.detect(img_path, class_names=["bowl", "person"], min_confidence=0.7)
    assert call_count == 1
    assert len(res2) == 1
    assert res2[0][0] == "person"

    # 3. Changing image bytes invalidates cache
    _make_rgb_image(img_path, color=(200, 100, 50), size=(100, 100))
    res3 = det.detect(img_path, class_names=["bowl", "person"], min_confidence=0.3)
    assert call_count == 2
    assert len(res3) == 2

    # 4. Corrupt cache file is ignored and recomputed
    cache_files = list(cache_dir.glob("*.json"))
    assert len(cache_files) >= 1
    for cf in cache_files:
        cf.write_text("{corrupt json", encoding="utf-8")
    res4 = det.detect(img_path, class_names=["bowl", "person"], min_confidence=0.3)
    assert call_count == 3
    assert len(res4) == 2


def test_detector_unsupported_model_raises():
    with pytest.raises(ValueError, match="Unsupported model"):
        ObjectDetector(model_name="nonexistent_model")


@pytest.mark.parametrize(
    "bad_payload",
    [
        # Out-of-range confidence
        {
            "model_name": "fasterrcnn_mobilenet_v3_large_fpn",
            "weights_name": "COCO_V1",
            "store_threshold": 0.3,
            "detections": [{"class_name": "person", "confidence": 1.5, "bbox": {"x1": 0.1, "y1": 0.1, "x2": 0.5, "y2": 0.5}}],
        },
        # Invalid bbox (x1 >= x2)
        {
            "model_name": "fasterrcnn_mobilenet_v3_large_fpn",
            "weights_name": "COCO_V1",
            "store_threshold": 0.3,
            "detections": [{"class_name": "person", "confidence": 0.9, "bbox": {"x1": 0.5, "y1": 0.1, "x2": 0.2, "y2": 0.5}}],
        },
        # Illegitimate category name not in model categories
        {
            "model_name": "fasterrcnn_mobilenet_v3_large_fpn",
            "weights_name": "COCO_V1",
            "store_threshold": 0.3,
            "detections": [{"class_name": "unicorn", "confidence": 0.9, "bbox": {"x1": 0.1, "y1": 0.1, "x2": 0.5, "y2": 0.5}}],
        },
        # Mismatched store_threshold
        {
            "model_name": "fasterrcnn_mobilenet_v3_large_fpn",
            "weights_name": "COCO_V1",
            "store_threshold": 0.9,
            "detections": [{"class_name": "person", "confidence": 0.9, "bbox": {"x1": 0.1, "y1": 0.1, "x2": 0.5, "y2": 0.5}}],
        },
    ],
)
def test_detector_rejects_invalid_cache_and_regenerates(tmp_path: Path, bad_payload: dict):
    img_path = tmp_path / "img.png"
    _make_rgb_image(img_path, color=(40, 50, 60), size=(100, 100))

    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    unrelated_cache = cache_dir / "unrelated_other_image.json"
    unrelated_cache.write_text("{}", encoding="utf-8")

    det = ObjectDetector(device="cpu", cache_dir=cache_dir, store_threshold=0.3)
    det.categories = ["__background__", "person", "bowl"]

    from ai_engine.detector import compute_file_sha256

    cpath = det._cache_path(compute_file_sha256(img_path))
    cpath.write_text(json.dumps(bad_payload), encoding="utf-8")

    class FakeModel:
        calls = 0

        def __call__(self, tensors):
            self.calls += 1
            return [
                {
                    "boxes": torch.tensor([[10.0, 10.0, 50.0, 50.0]]),
                    "scores": torch.tensor([0.92]),
                    "labels": torch.tensor([1]),
                }
            ]

    fake = FakeModel()
    det._model = fake

    res = det.detect(img_path, class_names=["person"])
    assert fake.calls == 1
    assert len(res) == 1
    assert res[0][0] == "person"
    assert unrelated_cache.exists()
