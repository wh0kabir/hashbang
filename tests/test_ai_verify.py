"""Deterministic unit tests for ai_engine.verify (no model download required)."""
from __future__ import annotations

from pathlib import Path

import pytest

from ai_engine.detector import CorruptImageError
from ai_engine.verify import VerifyConfig, verify_images
from shared.schema import (
    Annotation,
    AuditReport,
    BBox,
    DatasetInfo,
    ImageRecord,
    IssueType,
    Severity,
    Source,
    Summary,
)

CLASSES = ["person", "car", "dog", "bowl", "broccoli"]


class FakeDetector:
    model_name = "fake_detector"
    weights_name = "FAKE_V1"
    device = "cpu"

    def __init__(self, mapping: dict[str, list[tuple[str, float, BBox]]]):
        self.mapping = mapping

    def detect(self, image_path: str | Path, *, class_names=None, min_confidence=0.3):
        name = Path(image_path).name
        if name == "corrupt.jpg":
            raise CorruptImageError("cannot identify image file")
        items = self.mapping.get(name, [])
        allowed = set(class_names) if class_names is not None else None
        return [
            (c, conf, box)
            for c, conf, box in items
            if conf >= min_confidence and (allowed is None or c in allowed)
        ]


def _img(name: str, anns: list[Annotation] | None = None, *, width: int | None = 640, height: int | None = 480) -> ImageRecord:
    return ImageRecord(
        image_id=f"images/{name}",
        path=f"images/{name}",
        width=width,
        height=height,
        annotations=anns or [],
    )


@pytest.mark.parametrize("edge,value", [
    ("x1", -0.0000005), ("y1", -0.001), ("x2", 1.001), ("y2", 1.0000005),
])
def test_rounded_edge_matches_without_modifying_source(edge, value):
    box = BBox(x1=0, y1=0, x2=1, y2=1)
    original = box.model_copy(update={edge: value})
    rec = _img("a.jpg", [Annotation(class_id=0, class_name="person", bbox=original)])
    det = FakeDetector({"a.jpg": [("person", 0.92, box)]})
    assert verify_images(".", [rec], CLASSES, detector=det)[0] == []
    assert getattr(rec.annotations[0].bbox, edge) == value


@pytest.mark.parametrize("left,right", [(-0.0011, 1), (0, 1.0011), (0.5, 0.5), (0.8, 0.2)])
def test_invalid_extent_cannot_explain_a_detection(left, right):
    ann = Annotation(class_id=0, class_name="person", bbox=BBox(x1=left, y1=0, x2=right, y2=1))
    det = FakeDetector({"a.jpg": [("person", 0.92, BBox(x1=0, y1=0, x2=1, y2=1))]})
    issues, _ = verify_images(".", [_img("a.jpg", [ann])], CLASSES, detector=det)
    assert [i.type for i in issues] == [IssueType.MISSING_ANNOTATION]


def test_partial_overlap_with_other_class_does_not_hide_missing_label():
    person = BBox(x1=0, y1=0, x2=0.6, y2=1)
    dog = BBox(x1=0.4, y1=0, x2=1, y2=1)
    rec = _img("a.jpg", [Annotation(class_id=0, class_name="person", bbox=person)])
    det = FakeDetector({"a.jpg": [("person", 0.99, person), ("dog", 0.91, dog), ("dog", 0.8, dog)]})
    issues, _ = verify_images(".", [rec], CLASSES, detector=det)
    assert [(i.type, i.class_name, i.bbox) for i in issues] == [
        (IssueType.MISSING_ANNOTATION, "dog", dog)
    ]


def test_missing_annotation_and_empty_annotations():
    det = FakeDetector({
        "a.jpg": [("broccoli", 0.92, BBox(x1=0.1, y1=0.1, x2=0.5, y2=0.5))],
    })
    rec = _img("a.jpg", [])
    issues, info = verify_images(".", [rec], CLASSES, detector=det)

    assert len(rec.predictions) == 1
    assert len(issues) == 1
    iss = issues[0]
    assert iss.type == IssueType.MISSING_ANNOTATION
    assert iss.source == Source.AI
    assert iss.issue_id == ""
    assert iss.class_name == "broccoli"
    assert abs(iss.priority_score - 0.92) < 1e-4
    assert iss.severity == Severity.HIGH
    assert "suspected" in iss.message.lower()
    assert info.name == "fake_detector"
    assert info.flag_threshold == 0.7


def test_wrong_class_detection():
    ann = Annotation(class_id=0, class_name="person", bbox=BBox(x1=0.1, y1=0.1, x2=0.5, y2=0.5))
    det = FakeDetector({
        "a.jpg": [("car", 0.85, BBox(x1=0.1, y1=0.1, x2=0.5, y2=0.5))],
    })
    rec = _img("a.jpg", [ann])
    issues, _ = verify_images(".", [rec], CLASSES, detector=det)

    assert len(issues) == 1
    iss = issues[0]
    assert iss.type == IssueType.WRONG_CLASS
    assert iss.class_name == "person"
    assert iss.suggested_class == "car"
    assert iss.bbox == ann.bbox
    assert abs(iss.priority_score - 0.85 * 0.9) < 1e-4
    assert iss.severity == Severity.MEDIUM  # 0.765 in [0.55, 0.8)


def test_bad_box_position_detection():
    # Overlap IoU between [0.0, 0.0, 0.4, 0.4] (area 0.16) and [0.2, 0.0, 0.6, 0.4] (area 0.16):
    # inter = 0.2 * 0.4 = 0.08; union = 0.16 + 0.16 - 0.08 = 0.24 -> IoU = 0.3333 (in [0.1, 0.5))
    ann = Annotation(class_id=3, class_name="bowl", bbox=BBox(x1=0.0, y1=0.0, x2=0.4, y2=0.4))
    det_box = BBox(x1=0.2, y1=0.0, x2=0.6, y2=0.4)
    det = FakeDetector({"a.jpg": [("bowl", 0.8, det_box)]})
    rec = _img("a.jpg", [ann])
    issues, _ = verify_images(".", [rec], CLASSES, detector=det)

    assert len(issues) == 1
    iss = issues[0]
    assert iss.type == IssueType.BAD_BOX_POSITION
    assert iss.class_name == "bowl"
    assert iss.bbox == ann.bbox
    assert iss.suggested_bbox == det_box
    assert abs(iss.priority_score - 0.8 * 0.6) < 1e-4  # 0.48
    assert iss.severity == Severity.LOW


def test_correctly_labelled_and_low_confidence_detections():
    ann = Annotation(class_id=0, class_name="person", bbox=BBox(x1=0.1, y1=0.1, x2=0.5, y2=0.5))
    det = FakeDetector({
        "a.jpg": [
            ("person", 0.95, BBox(x1=0.1, y1=0.1, x2=0.5, y2=0.5)),
            ("dog", 0.45, BBox(x1=0.6, y1=0.6, x2=0.9, y2=0.9)),  # >=0.3 stored, <0.7 not flagged
        ]
    })
    rec = _img("a.jpg", [ann])
    issues, _ = verify_images(".", [rec], CLASSES, detector=det)

    assert len(rec.predictions) == 2
    assert issues == []


def test_multiple_overlapping_objects_and_duplicate_suppression():
    ann1 = Annotation(class_id=0, class_name="person", bbox=BBox(x1=0.0, y1=0.0, x2=0.4, y2=0.4))
    ann2 = Annotation(class_id=0, class_name="person", bbox=BBox(x1=0.5, y1=0.5, x2=0.9, y2=0.9))
    det = FakeDetector({
        "a.jpg": [
            # Exact match for ann1
            ("person", 0.95, BBox(x1=0.0, y1=0.0, x2=0.4, y2=0.4)),
            # Shifted match for ann2 (IoU ~0.33)
            ("person", 0.85, BBox(x1=0.7, y1=0.5, x2=1.0, y2=0.9)),
            # Two overlapping detections on an unlabelled dog -> only 1 MISSING_ANNOTATION
            ("dog", 0.90, BBox(x1=0.0, y1=0.6, x2=0.2, y2=0.8)),
            ("dog", 0.80, BBox(x1=0.01, y1=0.6, x2=0.21, y2=0.8)),
        ]
    })
    rec = _img("a.jpg", [ann1, ann2])
    issues, _ = verify_images(".", [rec], CLASSES, detector=det)

    types = [i.type for i in issues]
    assert types.count(IssueType.MISSING_ANNOTATION) == 1
    assert types.count(IssueType.BAD_BOX_POSITION) == 1
    assert len(issues) == 2


def test_invalid_annotation_boxes_and_unsupported_classes_ignored():
    invalid_ann = Annotation(class_id=0, class_name="person", bbox=BBox(x1=-0.2, y1=0.0, x2=0.5, y2=0.5))
    det = FakeDetector({
        "a.jpg": [
            ("person", 0.9, BBox(x1=0.1, y1=0.1, x2=0.4, y2=0.4)),
            ("giraffe", 0.99, BBox(x1=0.5, y1=0.5, x2=0.9, y2=0.9)),  # not in CLASSES
        ]
    })
    rec = _img("a.jpg", [invalid_ann])
    issues, _ = verify_images(".", [rec], CLASSES, detector=det)

    # invalid_ann is ignored as ground truth, so 'person' is flagged as MISSING_ANNOTATION; giraffe ignored
    assert len(rec.predictions) == 1
    assert len(issues) == 1
    assert issues[0].type == IssueType.MISSING_ANNOTATION
    assert issues[0].class_name == "person"


def test_corrupt_image_does_not_crash():
    det = FakeDetector({
        "good.jpg": [("car", 0.88, BBox(x1=0.1, y1=0.1, x2=0.5, y2=0.5))],
    })
    rec_meta_corrupt = _img("meta_corrupt.jpg", width=None, height=None)
    rec_read_corrupt = _img("corrupt.jpg")
    rec_good = _img("good.jpg")

    progress_calls: list[tuple[float, str]] = []
    issues, info = verify_images(
        ".",
        [rec_meta_corrupt, rec_read_corrupt, rec_good],
        CLASSES,
        detector=det,
        progress=lambda f, m: progress_calls.append((f, m)),
    )

    assert len(issues) == 1
    assert issues[0].image_id == "images/good.jpg"
    assert progress_calls[-1][0] == 1.0
    assert info.seconds_per_image is not None


def test_exact_threshold_boundaries_and_schema_serialization():
    det = FakeDetector({
        "b.jpg": [
            ("person", 0.70, BBox(x1=0.0, y1=0.0, x2=0.2, y2=0.2)),   # exact flag_threshold -> flagged
            ("car", 0.6999, BBox(x1=0.5, y1=0.5, x2=0.7, y2=0.7)),    # below -> not flagged
        ]
    })
    rec = _img("b.jpg")
    issues, info = verify_images(".", [rec], CLASSES, config=VerifyConfig(flag_threshold=0.7), detector=det)

    assert len(issues) == 1
    assert issues[0].class_name == "person"
    assert issues[0].severity == Severity.MEDIUM  # 0.70 * 1.0 = 0.70 in [0.55, 0.8)

    # Verify full AuditReport JSON round-trip
    report = AuditReport(
        dataset=DatasetInfo(name="test", root=".", class_names=CLASSES, num_images=1, num_annotations=0),
        model=info,
        summary=Summary(
            total_images=1,
            flagged_images=1,
            total_issues=1,
            issues_by_type={IssueType.MISSING_ANNOTATION.value: 1},
            issues_by_severity={Severity.MEDIUM.value: 1},
            quality_score=0.0,
        ),
        images=[rec],
        issues=issues,
    )
    roundtrip = AuditReport.model_validate_json(report.model_dump_json())
    assert len(roundtrip.issues) == 1
    assert len(roundtrip.images[0].predictions) == 2


def test_systemic_model_failure_propagates_and_does_not_return_empty():
    import pytest

    class BrokenModelDetector:
        model_name = "broken_detector"
        weights_name = "NONE"
        device = "cpu"

        def detect(self, image_path, *, class_names=None, min_confidence=0.3):
            raise RuntimeError("CUDA device-side assert or missing weights")

    rec = _img("a.jpg")
    with pytest.raises(RuntimeError, match="AI inference failed"):
        verify_images(".", [rec], CLASSES, detector=BrokenModelDetector())


def test_corrupt_images_logged_and_valid_images_still_audited():
    det = FakeDetector({
        "valid.jpg": [("person", 0.91, BBox(x1=0.1, y1=0.1, x2=0.5, y2=0.5))],
    })
    skipped: list[dict[str, str]] = []
    issues, info = verify_images(
        ".",
        [_img("corrupt.jpg"), _img("valid.jpg")],
        CLASSES,
        detector=det,
        skipped_images=skipped,
    )
    assert len(skipped) == 1
    assert skipped[0]["image_id"] == "images/corrupt.jpg"
    assert len(issues) == 1
    assert issues[0].image_id == "images/valid.jpg"
    assert info.seconds_per_image is not None


def test_all_corrupt_images_reports_none_seconds_per_image():
    det = FakeDetector({})
    skipped: list[dict[str, str]] = []
    issues, info = verify_images(
        ".",
        [_img("corrupt.jpg"), _img("meta_corrupt.jpg", width=None, height=None)],
        CLASSES,
        detector=det,
        skipped_images=skipped,
    )
    assert issues == []
    assert len(skipped) == 2
    assert info.seconds_per_image is None


def test_generic_model_oserror_propagates_and_is_not_treated_as_corrupt():
    import pytest

    class WeightsMissingDetector:
        model_name = "broken_weights"
        weights_name = "NONE"
        device = "cpu"

        def detect(self, image_path, *, class_names=None, min_confidence=0.3):
            raise OSError("WinError 126: model DLL or weights file missing")

    rec = _img("a.jpg")
    with pytest.raises(RuntimeError, match="AI inference failed"):
        verify_images(".", [rec], CLASSES, detector=WeightsMissingDetector())
