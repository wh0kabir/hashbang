"""Pretrained object detector with class-name mapping and persistent cache (owner: C).

Uses torchvision's Faster R-CNN models with official pretrained DEFAULT weights.
No model training is performed. Predictions are cached to `.cache/predictions/`
keyed by image content hash, model name, weights identifier, and store threshold.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Optional, Sequence

import torch
from PIL import Image
from torchvision.models.detection import (
    FasterRCNN_MobileNet_V3_Large_FPN_Weights,
    FasterRCNN_ResNet50_FPN_Weights,
    fasterrcnn_mobilenet_v3_large_fpn,
    fasterrcnn_resnet50_fpn,
)

from shared.schema import BBox

DEFAULT_MODEL_NAME = "fasterrcnn_mobilenet_v3_large_fpn"
DEFAULT_CACHE_DIR = Path(".cache/predictions")
DEFAULT_STORE_THRESHOLD = 0.3

_MODEL_REGISTRY: dict[str, tuple[Any, Any]] = {
    "fasterrcnn_mobilenet_v3_large_fpn": (
        fasterrcnn_mobilenet_v3_large_fpn,
        FasterRCNN_MobileNet_V3_Large_FPN_Weights,
    ),
    "fasterrcnn_resnet50_fpn": (
        fasterrcnn_resnet50_fpn,
        FasterRCNN_ResNet50_FPN_Weights,
    ),
}

_IGNORED_CATEGORIES = {"", "N/A", "__background__", "background"}


def select_device(preferred: Optional[str] = None) -> str:
    """Select the best available torch execution device (CUDA, MPS, or CPU)."""
    if preferred is not None:
        return preferred
    if torch.cuda.is_available():
        return "cuda"
    if hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
        return "mps"
    return "cpu"


def compute_file_sha256(path: str | Path) -> str:
    """Return the hex SHA-256 digest of a file's raw bytes."""
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def map_coco_label(
    label_id: int,
    categories: Sequence[str],
    class_names: Optional[Sequence[str]] = None,
) -> Optional[str]:
    """Map a torchvision numeric label ID to a valid class name.

    TorchVision COCO models use 91-class indices with 'N/A' gaps, whereas YOLO
    datasets use contiguous 0-based indices. Matching is performed strictly by
    class name, never by numeric ID. Returns None for unsupported or N/A classes.
    """
    if label_id < 0 or label_id >= len(categories):
        return None
    name = categories[label_id]
    if not name or name in _IGNORED_CATEGORIES:
        return None
    if class_names is not None and name not in class_names:
        return None
    return name


def _clamp01(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def normalize_xyxy_box(
    x1: float, y1: float, x2: float, y2: float, width: int, height: int
) -> Optional[BBox]:
    """Convert pixel xyxy coordinates into a clamped normalized BBox.

    Returns None if image dimensions are non-positive or the resulting box has
    zero/negative area.
    """
    if width <= 0 or height <= 0:
        return None
    nx1 = _clamp01(x1 / width)
    ny1 = _clamp01(y1 / height)
    nx2 = _clamp01(x2 / width)
    ny2 = _clamp01(y2 / height)
    if nx2 <= nx1 or ny2 <= ny1:
        return None
    return BBox(x1=nx1, y1=ny1, x2=nx2, y2=ny2)


class ObjectDetector:
    """Pretrained torchvision Faster R-CNN wrapper with persistent disk caching."""

    def __init__(
        self,
        model_name: str = DEFAULT_MODEL_NAME,
        *,
        device: Optional[str] = None,
        cache_dir: str | Path = DEFAULT_CACHE_DIR,
        store_threshold: float = DEFAULT_STORE_THRESHOLD,
    ) -> None:
        if model_name not in _MODEL_REGISTRY:
            supported = ", ".join(sorted(_MODEL_REGISTRY))
            raise ValueError(f"Unsupported model '{model_name}'. Choose from: {supported}")

        self.model_name = model_name
        self.device = select_device(device)
        self.cache_dir = Path(cache_dir)
        self.store_threshold = float(store_threshold)

        _, weights_enum = _MODEL_REGISTRY[model_name]
        self._weights_obj = weights_enum.DEFAULT
        self.weights_name: str = getattr(self._weights_obj, "name", str(self._weights_obj))
        self.categories: list[str] = list(self._weights_obj.meta.get("categories", []))
        self._transforms = self._weights_obj.transforms()
        self._model: Optional[torch.nn.Module] = None

    def _ensure_model(self) -> torch.nn.Module:
        """Load the pretrained model once per detector instance."""
        if self._model is None:
            builder, _ = _MODEL_REGISTRY[self.model_name]
            model = builder(weights=self._weights_obj)
            model.eval()
            model.to(self.device)
            self._model = model
        return self._model

    def _cache_key(self, image_sha256: str) -> str:
        payload = f"{image_sha256}|{self.model_name}|{self.weights_name}|{self.store_threshold:.4f}"
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def _cache_path(self, image_sha256: str) -> Path:
        return self.cache_dir / f"{self._cache_key(image_sha256)}.json"

    def _read_cache(self, cache_file: Path) -> Optional[list[tuple[str, float, BBox]]]:
        if not cache_file.exists():
            return None
        try:
            raw = json.loads(cache_file.read_text(encoding="utf-8"))
            if not isinstance(raw, dict) or raw.get("model_name") != self.model_name:
                return None
            if raw.get("weights_name") != self.weights_name:
                return None
            items = raw.get("detections")
            if not isinstance(items, list):
                return None
            results: list[tuple[str, float, BBox]] = []
            for item in items:
                cls_name = str(item["class_name"])
                conf = float(item["confidence"])
                b = item["bbox"]
                bbox = BBox(x1=float(b["x1"]), y1=float(b["y1"]), x2=float(b["x2"]), y2=float(b["y2"]))
                results.append((cls_name, conf, bbox))
            return results
        except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError):
            return None

    def _write_cache(self, cache_file: Path, detections: list[tuple[str, float, BBox]]) -> None:
        try:
            cache_file.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "model_name": self.model_name,
                "weights_name": self.weights_name,
                "store_threshold": self.store_threshold,
                "detections": [
                    {
                        "class_name": cls_name,
                        "confidence": conf,
                        "bbox": {
                            "x1": bbox.x1,
                            "y1": bbox.y1,
                            "x2": bbox.x2,
                            "y2": bbox.y2,
                        },
                    }
                    for cls_name, conf, bbox in detections
                ],
            }
            cache_file.write_text(json.dumps(payload), encoding="utf-8")
        except OSError:
            pass

    def detect(
        self,
        image_path: str | Path,
        *,
        class_names: Optional[Sequence[str]] = None,
        min_confidence: Optional[float] = None,
    ) -> list[tuple[str, float, BBox]]:
        """Run object detection on an image and return (class_name, confidence, BBox).

        Results are cached at `store_threshold` (0.3 by default) independently of
        downstream `flag_threshold` or `class_names` filtering.
        """
        path = Path(image_path)
        threshold = self.store_threshold if min_confidence is None else float(min_confidence)

        image_sha256 = compute_file_sha256(path)
        cache_file = self._cache_path(image_sha256)
        raw_detections = self._read_cache(cache_file)

        if raw_detections is None:
            with Image.open(path) as img:
                rgb = img.convert("RGB")
                width, height = rgb.size
                tensor = self._transforms(rgb).to(self.device)

            model = self._ensure_model()
            with torch.inference_mode():
                outputs = model([tensor])

            output = outputs[0]
            boxes = output["boxes"].detach().cpu().tolist()
            scores = output["scores"].detach().cpu().tolist()
            labels = output["labels"].detach().cpu().tolist()

            raw_detections = []
            for box, score, label_id in zip(boxes, scores, labels):
                conf = float(score)
                if conf < self.store_threshold:
                    continue
                cls_name = map_coco_label(int(label_id), self.categories)
                if cls_name is None:
                    continue
                bbox = normalize_xyxy_box(box[0], box[1], box[2], box[3], width, height)
                if bbox is None:
                    continue
                raw_detections.append((cls_name, conf, bbox))

            self._write_cache(cache_file, raw_detections)

        allowed = set(class_names) if class_names is not None else None
        filtered: list[tuple[str, float, BBox]] = []
        for cls_name, conf, bbox in raw_detections:
            if conf < threshold:
                continue
            if allowed is not None and cls_name not in allowed:
                continue
            filtered.append((cls_name, conf, bbox))
        return filtered
