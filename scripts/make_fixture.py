"""Regenerate shared/sample_audit_report.json - a MOCK report so the frontend
can be built before the backend/AI engine exist. All values are invented;
boxes will not line up with the real pictures. Never quote these numbers.

    python scripts/make_fixture.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from shared.schema import (  # noqa: E402
    Annotation, AuditReport, BBox, DatasetInfo, ImageRecord, Issue, IssueType,
    ModelInfo, Prediction, Severity, Source, Summary, save_report,
)

NAMES = ["person", "car", "dog", "chair", "bowl"]
ROOT = "datasets/coco128"


def img(name, anns=(), preds=()):
    p = f"images/train2017/{name}"
    return ImageRecord(
        image_id=p, path=p, width=640, height=480,
        annotations=[Annotation(class_id=c, class_name=NAMES[c], bbox=BBox.from_yolo(*b)) for c, b in anns],
        predictions=[Prediction(class_id=c, class_name=NAMES[c], confidence=conf, bbox=BBox.from_yolo(*b)) for c, conf, b in preds],
    )


images = [
    img("000000000009.jpg", [(4, (0.48, 0.69, 0.95, 0.60))], [(4, 0.97, (0.48, 0.69, 0.95, 0.60)), (4, 0.91, (0.74, 0.25, 0.50, 0.47))]),
    img("000000000025.jpg", [(2, (0.50, 0.50, 0.40, 0.60))], [(2, 0.88, (0.52, 0.52, 0.30, 0.50))]),
    img("000000000030.jpg", [(3, (0.30, 0.50, 0.20, 0.30))], [(0, 0.93, (0.30, 0.50, 0.20, 0.30))]),
    img("000000000034.jpg", [], [(0, 0.95, (0.40, 0.50, 0.20, 0.60))]),
    img("000000000036.jpg", [(0, (0.40, 0.50, 0.20, 0.60))], [(0, 0.96, (0.40, 0.50, 0.20, 0.60))]),
    img("000000000042.jpg", [(1, (0.40, 0.50, 1.20, 0.60))]),
]


def issue(n, image, t, src, sev, prio, **kw):
    return Issue(issue_id=f"ISS-{n:04d}", image_id=f"images/train2017/{image}", type=t, source=src,
                 severity=sev, priority_score=prio, **kw)


issues = [
    issue(1, "000000000034.jpg", IssueType.MISSING_ANNOTATION, Source.AI, Severity.HIGH, 0.95,
          confidence=0.95, class_name="person", bbox=BBox.from_yolo(0.40, 0.50, 0.20, 0.60),
          message="Detector found a 'person' (0.95) with no matching label."),
    issue(2, "000000000030.jpg", IssueType.WRONG_CLASS, Source.AI, Severity.HIGH, 0.84,
          confidence=0.93, class_name="chair", suggested_class="person", bbox=BBox.from_yolo(0.30, 0.50, 0.20, 0.30),
          message="Labelled 'chair' but detector sees 'person' (0.93) at the same location."),
    issue(3, "000000000025.jpg", IssueType.BAD_BOX_POSITION, Source.AI, Severity.MEDIUM, 0.53,
          confidence=0.88, class_name="dog", bbox=BBox.from_yolo(0.50, 0.50, 0.40, 0.60),
          suggested_bbox=BBox.from_yolo(0.52, 0.52, 0.30, 0.50),
          message="Label box overlaps detector box with IoU 0.45 - possible mis-sized box."),
    issue(4, "000000000042.jpg", IssueType.INVALID_ANNOTATION, Source.RULES, Severity.HIGH, 0.9,
          class_name="car", bbox=BBox.from_yolo(0.40, 0.50, 1.20, 0.60),
          message="Box extends outside the image (x2 > 1)."),
    issue(5, "000000000036.jpg", IssueType.NEAR_DUPLICATE_IMAGE, Source.RULES, Severity.MEDIUM, 0.5,
          related_image_id="images/train2017/000000000034.jpg",
          message="Perceptual-hash distance 3 to 000000000034.jpg."),
]
flagged = len({i.image_id for i in issues})

report = AuditReport(
    created_at="MOCK",
    dataset=DatasetInfo(name="MOCK sample", root=ROOT, class_names=NAMES, num_images=len(images),
                        num_annotations=sum(len(i.annotations) for i in images),
                        class_distribution={"person": 2, "car": 1, "dog": 1, "chair": 1, "bowl": 1}),
    model=ModelInfo(name="MOCK", weights="MOCK"),
    summary=Summary(total_images=len(images), flagged_images=flagged, total_issues=len(issues),
                    issues_by_type={t.value: sum(i.type == t for i in issues) for t in IssueType if any(i.type == t for i in issues)},
                    issues_by_severity={s.value: sum(i.severity == s for i in issues) for s in Severity},
                    quality_score=round(100 * (1 - flagged / len(images)), 1), processing_seconds=0.0),
    images=images, issues=issues,
)
save_report(report, "shared/sample_audit_report.json")
save_report(report, "frontend/public/mock_report.json")  # for VITE_MOCK=1 dev with no server
print("wrote shared/sample_audit_report.json and frontend/public/mock_report.json")
