"""DataLens AI - the shared contract.

Every module reads or writes these models. This file is the ONLY thing the
three workstreams must agree on. Rules:
  * Add fields freely (give them defaults). Never rename or remove a field
    without telling the whole team - three people are coding against this.
  * Boxes are NORMALISED xyxy (0-1, origin top-left). Convert YOLO's
    cx,cy,w,h with BBox.from_yolo().
  * Paths in ImageRecord are relative to DatasetInfo.root.
"""
from __future__ import annotations

from enum import Enum
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, Field

SCHEMA_VERSION = "1.0"


class IssueType(str, Enum):
    MISSING_ANNOTATION = "missing_annotation"      # AI: confident object with no matching label
    WRONG_CLASS = "wrong_class"                    # AI: box matches an object but class disagrees
    BAD_BOX_POSITION = "bad_box_position"          # AI: same class, but low IoU with detection
    DUPLICATE_IMAGE = "duplicate_image"            # rules: identical file content
    NEAR_DUPLICATE_IMAGE = "near_duplicate_image"  # rules: perceptual-hash match
    CORRUPT_IMAGE = "corrupt_image"                # rules: file cannot be decoded
    INVALID_ANNOTATION = "invalid_annotation"      # rules: malformed line / out of range / zero area
    EMPTY_LABEL = "empty_label"                    # rules: image has no annotations at all


class Severity(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class ReviewStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"   # reviewer confirms: this really is a dataset error
    REJECTED = "rejected"   # reviewer says: false alarm


class Source(str, Enum):
    RULES = "rules"
    AI = "ai"


class BBox(BaseModel):
    """Normalised xyxy box. NOT range-validated on purpose: out-of-range boxes
    are exactly what the rule engine needs to be able to represent and flag."""

    x1: float
    y1: float
    x2: float
    y2: float

    @classmethod
    def from_yolo(cls, cx: float, cy: float, w: float, h: float) -> "BBox":
        return cls(x1=cx - w / 2, y1=cy - h / 2, x2=cx + w / 2, y2=cy + h / 2)

    def to_yolo(self) -> tuple[float, float, float, float]:
        return ((self.x1 + self.x2) / 2, (self.y1 + self.y2) / 2, self.x2 - self.x1, self.y2 - self.y1)

    @property
    def area(self) -> float:
        return max(0.0, self.x2 - self.x1) * max(0.0, self.y2 - self.y1)

    def is_valid(self) -> bool:
        return (
            0.0 <= self.x1 < self.x2 <= 1.0
            and 0.0 <= self.y1 < self.y2 <= 1.0
        )

    def iou(self, other: "BBox") -> float:
        ix1, iy1 = max(self.x1, other.x1), max(self.y1, other.y1)
        ix2, iy2 = min(self.x2, other.x2), min(self.y2, other.y2)
        inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
        union = self.area + other.area - inter
        return inter / union if union > 0 else 0.0


class Annotation(BaseModel):
    class_id: int
    class_name: str
    bbox: BBox
    line_no: Optional[int] = None  # 1-based line in the YOLO .txt file


class Prediction(BaseModel):
    class_id: int          # index into DatasetInfo.class_names
    class_name: str
    confidence: float
    bbox: BBox


class ImageRecord(BaseModel):
    image_id: str          # unique, stable: path relative to root, e.g. "images/train2017/000000000009.jpg"
    path: str              # relative to DatasetInfo.root
    width: Optional[int] = None    # None if the image is corrupt
    height: Optional[int] = None
    annotations: list[Annotation] = Field(default_factory=list)
    predictions: list[Prediction] = Field(default_factory=list)  # filled by ai_engine


class Issue(BaseModel):
    issue_id: str                       # "ISS-0001", assigned by backend.pipeline
    image_id: str
    type: IssueType
    source: Source
    severity: Severity
    priority_score: float = 0.0         # 0-1, higher = review first
    confidence: Optional[float] = None  # detector confidence (AI issues)
    class_name: Optional[str] = None    # the class the issue is about (existing label)
    suggested_class: Optional[str] = None   # wrong_class: what the model thinks it is
    bbox: Optional[BBox] = None         # the box to highlight (existing label or AI detection)
    suggested_bbox: Optional[BBox] = None   # bad_box_position: the detector's box
    related_image_id: Optional[str] = None  # duplicates: the image it matches
    message: str = ""                   # one human-readable sentence
    review_status: ReviewStatus = ReviewStatus.PENDING
    # --- Round 2 (all additive) ---
    fixable: bool = False                   # an automatic fix exists for this issue type
    fix_action: Optional[str] = None        # add_label | change_class | move_box | quarantine_image
    fix_status: str = "none"                # none | applied (the server fills this from runs/<id>/fixes.json)
    rule_applied: Optional[str] = None      # the profile rule behind the flag, e.g. "min_box_pixels=40: box is 30 px"
    confidence_tier: Optional[str] = None   # AI issues: "high" (>= 0.8) or "review" (< 0.8); None for rule issues


class DatasetInfo(BaseModel):
    name: str
    root: str                           # absolute or repo-relative path to dataset root
    class_names: list[str]
    num_images: int
    num_annotations: int
    class_distribution: dict[str, int] = Field(default_factory=dict)  # class name -> box count


class ModelInfo(BaseModel):
    name: str                           # e.g. "fasterrcnn_mobilenet_v3_large_fpn"
    weights: str = ""                   # e.g. "COCO_V1"
    device: str = "cpu"
    flag_threshold: float = 0.7
    seconds_per_image: Optional[float] = None


class Summary(BaseModel):
    total_images: int
    flagged_images: int
    total_issues: int
    issues_by_type: dict[str, int] = Field(default_factory=dict)
    issues_by_severity: dict[str, int] = Field(default_factory=dict)
    quality_score: float                # 100 * (1 - flagged_images / total_images), 1 decimal
    processing_seconds: float = 0.0


class AuditProfile(BaseModel):
    """The customer's rulebook. Same photos, different profile, different result."""

    name: str = "Default"
    allowed_classes: Optional[list[str]] = None   # None = every class is in scope
    min_box_pixels: int = Field(4, ge=1, le=200)  # shorter side in pixels
    empty_label_policy: Literal["flag", "allow"] = "flag"
    ai_confidence: float = Field(0.7, ge=0.3, le=0.95)


class AuditReport(BaseModel):
    schema_version: str = SCHEMA_VERSION
    created_at: str = ""                # ISO timestamp
    dataset: DatasetInfo
    model: Optional[ModelInfo] = None   # None when run with --no-ai
    summary: Summary
    images: list[ImageRecord] = Field(default_factory=list)
    issues: list[Issue] = Field(default_factory=list)
    profile: Optional[AuditProfile] = None      # None in reports made before Round 2 (= default profile)
    parent_report_id: Optional[str] = None      # set on a re-audit: the report it re-audited


def save_report(report: AuditReport, path: str | Path) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(report.model_dump_json(indent=2), encoding="utf-8")


def load_report(path: str | Path) -> AuditReport:
    return AuditReport.model_validate_json(Path(path).read_text(encoding="utf-8"))
