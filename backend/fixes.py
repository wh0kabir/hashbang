"""Round 2: suggested fixes, image status and the corrected dataset (owner: C).

Pure functions, no web code. The server keeps the *state* (which fixes are
applied) in runs/<id>/fixes.json; this module turns report + state into
previews, current labels, image statuses and corrected label files.

The original dataset is never written to. Corrected label files are built in
memory from the original file plus the applied changes, line by line, so a
label file with no applied change is copied byte for byte.
"""
from __future__ import annotations

from pathlib import Path
from typing import Iterable, Optional

from shared.schema import Annotation, AuditReport, BBox, ImageRecord, Issue, IssueType, Source

# issue type -> automatic fix. Everything else stays a manual decision.
FIX_ACTIONS: dict[IssueType, str] = {
    IssueType.MISSING_ANNOTATION: "add_label",
    IssueType.WRONG_CLASS: "change_class",
    IssueType.BAD_BOX_POSITION: "move_box",
    IssueType.CORRUPT_IMAGE: "quarantine_image",
    IssueType.INVALID_ANNOTATION: "quarantine_image",
}
NOT_FIXABLE_REASON: dict[IssueType, str] = {
    IssueType.DUPLICATE_IMAGE: "Duplicate images are not fixed automatically. Decide which copy to keep.",
    IssueType.NEAR_DUPLICATE_IMAGE: "Near-duplicate images are not fixed automatically. Decide which copy to keep.",
    IssueType.EMPTY_LABEL: "Empty label files are not fixed automatically: the photo may truly contain nothing.",
}
LABEL_ACTIONS = {"add_label", "change_class", "move_box"}
HIGH_TIER = 0.8
BOX_TOL = 1e-6


def confidence_tier(issue: Issue) -> Optional[str]:
    """AI issues: "high" at >= 0.8 detector confidence, otherwise "review". Rule issues: None."""
    if issue.source != Source.AI or issue.confidence is None:
        return None
    return "high" if issue.confidence >= HIGH_TIER else "review"


def annotate_static(issue: Issue) -> None:
    """Fill the fields that depend only on the issue itself."""
    action = FIX_ACTIONS.get(issue.type)
    issue.fixable = action is not None
    issue.fix_action = action
    issue.confidence_tier = confidence_tier(issue)


def _same_box(a: BBox, b: BBox) -> bool:
    return all(abs(x - y) <= BOX_TOL for x, y in zip((a.x1, a.y1, a.x2, a.y2), (b.x1, b.y1, b.x2, b.y2)))


def find_annotation(image: ImageRecord, issue: Issue) -> Optional[Annotation]:
    """The label an AI issue is about (same class, same box)."""
    if issue.bbox is None:
        return None
    for ann in image.annotations:
        if ann.class_name == issue.class_name and _same_box(ann.bbox, issue.bbox):
            return ann
    return None


def _side(class_name: Optional[str], bbox: Optional[BBox], line_no: Optional[int] = None) -> dict:
    out: dict = {"class_name": class_name}
    if line_no is not None:
        out["line_no"] = line_no
    out["bbox"] = bbox.model_dump() if bbox else None
    return out


def build_fix(report: AuditReport, issue: Issue) -> tuple[Optional[dict], Optional[dict], Optional[str]]:
    """(original, suggested, reason_if_not_fixable) for one issue."""
    action = FIX_ACTIONS.get(issue.type)
    if action is None:
        return None, None, NOT_FIXABLE_REASON.get(issue.type, "This issue type has no automatic fix.")
    if action == "quarantine_image":
        return None, None, None
    if action == "add_label":
        if issue.bbox is None or issue.class_name not in report.dataset.class_names:
            return None, None, "The detector box for this flag is missing."
        return None, _side(issue.class_name, issue.bbox), None
    image = next((im for im in report.images if im.image_id == issue.image_id), None)
    ann = find_annotation(image, issue) if image else None
    if ann is None:
        return None, None, "The label this flag is about was not found in the audited labels."
    original = _side(ann.class_name, ann.bbox, ann.line_no)
    if action == "change_class":
        if issue.suggested_class not in report.dataset.class_names:
            return None, None, "The suggested class is not in this dataset's class list."
        return original, _side(issue.suggested_class, ann.bbox), None
    # move_box
    if issue.suggested_bbox is None:
        return None, None, "The detector box for this flag is missing."
    return original, _side(ann.class_name, issue.suggested_bbox), None


# ---------- image status (contract section 2) ----------
def status_counts(issues: Iterable[Issue]) -> dict[str, int]:
    c = {"pending": 0, "approved": 0, "rejected": 0, "applied": 0}
    for i in issues:
        c[i.review_status.value] += 1
        if i.fix_status == "applied":
            c["applied"] += 1
    return c


def image_status(issues: list[Issue]) -> str:
    """First matching rule wins: quarantined, pending, corrected, confirmed, no_issues_flagged."""
    if any(i.fix_status == "applied" and i.fix_action == "quarantine_image" for i in issues):
        return "quarantined"
    if any(i.review_status.value == "pending" for i in issues):
        return "pending"
    if any(i.fix_status == "applied" for i in issues):
        return "corrected"
    if any(i.review_status.value == "approved" for i in issues):
        return "confirmed"
    return "no_issues_flagged"


# ---------- current labels ----------
def current_annotations(report: AuditReport, image: ImageRecord, changes: list[dict]) -> list[Annotation]:
    """The image's labels with every applied change on it (changes = active change dicts)."""
    names = report.dataset.class_names
    anns = [a.model_copy(deep=True) for a in image.annotations]
    for ch in changes:
        if ch["image_id"] != image.image_id or ch["action"] not in LABEL_ACTIONS:
            continue
        sug = ch["suggested"]
        if ch["action"] == "add_label":
            anns.append(Annotation(class_id=names.index(sug["class_name"]), class_name=sug["class_name"],
                                   bbox=BBox(**sug["bbox"]), line_no=None))
            continue
        line_no = ch["original"]["line_no"]
        for a in anns:
            if a.line_no == line_no:
                if ch["action"] == "change_class":
                    a.class_name, a.class_id = sug["class_name"], names.index(sug["class_name"])
                else:
                    a.bbox = BBox(**sug["bbox"])
    return anns


def label_path_for(image_path: str) -> str:
    """images/<split>/x.jpg -> labels/<split>/x.txt (same rule as backend.dataset)."""
    p = Path(image_path)
    rel = p.relative_to("images")
    return (Path("labels") / rel).with_suffix(".txt").as_posix()


def _yolo_line(class_id: int, bbox: BBox) -> str:
    cx, cy, w, h = bbox.to_yolo()
    return f"{class_id} {cx:.6f} {cy:.6f} {w:.6f} {h:.6f}"


def corrected_label_text(original_text: str, changes: list[dict], class_names: list[str]) -> str:
    """Apply label changes to one label file's text. Untouched lines are kept verbatim."""
    lines = original_text.splitlines()
    added: list[str] = []
    for ch in changes:
        sug = ch["suggested"]
        if ch["action"] == "add_label":
            added.append(_yolo_line(class_names.index(sug["class_name"]), BBox(**sug["bbox"])))
            continue
        k = ch["original"]["line_no"] - 1
        if not 0 <= k < len(lines):
            continue
        parts = lines[k].split()
        if ch["action"] == "change_class":
            parts[0] = str(class_names.index(sug["class_name"]))
            lines[k] = " ".join(parts)
        elif ch["action"] == "move_box":
            lines[k] = _yolo_line(int(float(parts[0])), BBox(**sug["bbox"]))
    out = [l for l in lines] + added
    return "\n".join(out) + ("\n" if out else "")


def label_line_matches(text: str, line_no: int, class_name: str, bbox: BBox, class_names: list[str]) -> bool:
    """Does line `line_no` of a label file still say what the audit read? (for 409 source_changed)"""
    lines = text.splitlines()
    if not 1 <= line_no <= len(lines):
        return False
    parts = lines[line_no - 1].split()
    try:
        cid = int(float(parts[0]))
        b = BBox.from_yolo(*(float(x) for x in parts[1:5]))
    except (ValueError, IndexError, TypeError):
        return False
    return 0 <= cid < len(class_names) and class_names[cid] == class_name and _same_box(b, bbox)
