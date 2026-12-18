"""Rule-based (non-AI) checks (owner: B).

Four checks, no machine learning involved:
  1. exact duplicates      - identical file bytes (md5 fingerprint)
  2. near-duplicates       - perceptual hash (pHash) within NEAR_DUP_MAX_DISTANCE bits
  3. invalid annotations   - box outside the image / zero size / extremely tiny
  4. empty labels          - decodable image with no boxes at all
"""
from __future__ import annotations

import hashlib
from pathlib import Path

import imagehash
from PIL import Image

from shared.schema import DatasetInfo, ImageRecord, Issue, IssueType, Severity, Source

NEAR_DUP_MAX_DISTANCE = 5    # Hamming distance out of 64 bits; <=5 means "looks the same"
NEAR_DUP_STRONG = 2          # <=2 bits: almost certainly the same picture -> medium severity
EDGE_TOLERANCE = 0.001       # labels often overshoot an edge by rounding (e.g. 1.0000005); ignore <0.1%
TINY_BOX_PIXELS = 4          # a box under 4 px wide or tall is almost certainly a slip of the mouse
PRIORITY = {Severity.HIGH: 0.9, Severity.MEDIUM: 0.5, Severity.LOW: 0.2}


def _issue(image_id: str, type_: IssueType, sev: Severity, message: str, **kw) -> Issue:
    return Issue(issue_id="", image_id=image_id, type=type_, source=Source.RULES, severity=sev,
                 priority_score=PRIORITY[sev], message=message, **kw)


def _md5(path: Path) -> str | None:
    try:
        return hashlib.md5(path.read_bytes()).hexdigest()
    except OSError:
        return None


def find_exact_duplicates(root: Path, images: list[ImageRecord]) -> list[Issue]:
    first_seen: dict[str, str] = {}
    out = []
    for rec in sorted(images, key=lambda r: r.image_id):
        digest = _md5(root / rec.path)
        if digest is None:
            continue
        if digest in first_seen:
            orig = first_seen[digest]
            out.append(_issue(rec.image_id, IssueType.DUPLICATE_IMAGE, Severity.MEDIUM,
                              f"Identical file to {Path(orig).name}.", related_image_id=orig))
        else:
            first_seen[digest] = rec.image_id
    return out


def find_near_duplicates(root: Path, images: list[ImageRecord], exact_dups: set[str]) -> list[Issue]:
    hashes: list[tuple[str, imagehash.ImageHash]] = []
    for rec in sorted(images, key=lambda r: r.image_id):
        if rec.width is None or rec.image_id in exact_dups:   # corrupt, or already an exact duplicate
            continue
        try:
            with Image.open(root / rec.path) as im:
                hashes.append((rec.image_id, imagehash.phash(im)))
        except Exception:
            continue
    out, flagged = [], set()
    for i, (a, ha) in enumerate(hashes):                      # brute force: fine up to a few thousand
        for b, hb in hashes[i + 1:]:
            if b in flagged:
                continue
            dist = ha - hb
            if dist <= NEAR_DUP_MAX_DISTANCE:
                sev = Severity.MEDIUM if dist <= NEAR_DUP_STRONG else Severity.LOW
                out.append(_issue(b, IssueType.NEAR_DUPLICATE_IMAGE, sev,
                                  f"Looks almost identical to {Path(a).name} "
                                  f"(perceptual-hash distance {dist} of 64).", related_image_id=a))
                flagged.add(b)
    return out


def find_invalid_boxes(images: list[ImageRecord], tiny_px: int = TINY_BOX_PIXELS) -> list[Issue]:
    """tiny_px comes from the audit profile (min_box_pixels); default 4."""
    out = []
    for rec in images:
        for ann in rec.annotations:
            b = ann.bbox
            where = f" (line {ann.line_no})" if ann.line_no else ""
            t = EDGE_TOLERANCE
            outside = b.x1 < -t or b.y1 < -t or b.x2 > 1 + t or b.y2 > 1 + t
            if outside or b.x2 <= b.x1 or b.y2 <= b.y1:
                if b.x2 <= b.x1 or b.y2 <= b.y1:
                    why = "has zero or negative size"
                else:
                    edges = [n for n, bad in (("left", b.x1 < -t), ("top", b.y1 < -t),
                                              ("right", b.x2 > 1 + t), ("bottom", b.y2 > 1 + t)) if bad]
                    why = "extends outside the image (" + ", ".join(edges) + " edge)"
                out.append(_issue(rec.image_id, IssueType.INVALID_ANNOTATION, Severity.HIGH,
                                  f"'{ann.class_name}' box{where} {why}.", class_name=ann.class_name, bbox=b))
            elif rec.width and rec.height:
                wpx, hpx = (b.x2 - b.x1) * rec.width, (b.y2 - b.y1) * rec.height
                if min(wpx, hpx) < tiny_px:
                    rule = (f"min_box_pixels={tiny_px}: box is {min(wpx, hpx):.0f} px"
                            if tiny_px != TINY_BOX_PIXELS else None)
                    out.append(_issue(rec.image_id, IssueType.INVALID_ANNOTATION, Severity.LOW,
                                      f"'{ann.class_name}' box{where} is only {wpx:.1f} x {hpx:.1f} pixels.",
                                      class_name=ann.class_name, bbox=b, rule_applied=rule))
    return out


def find_empty_labels(images: list[ImageRecord]) -> list[Issue]:
    return [_issue(r.image_id, IssueType.EMPTY_LABEL, Severity.LOW,
                   "Image has no annotations. Fine if it is truly empty, otherwise labels are missing.")
            for r in images if r.width is not None and not r.annotations]


def run_rule_checks(root: str | Path, dataset: DatasetInfo, images: list[ImageRecord], *,
                    tiny_px: int = TINY_BOX_PIXELS, flag_empty: bool = True) -> list[Issue]:
    """Exact duplicates (file hash), near-duplicates (perceptual hash),
    invalid annotations, empty labels. source=Source.RULES for every issue.
    Duplicate issues set related_image_id to the image they match.
    tiny_px / flag_empty come from the audit profile (min_box_pixels / empty_label_policy).
    """
    root = Path(root)
    exact = find_exact_duplicates(root, images)
    return (exact
            + find_near_duplicates(root, images, {i.image_id for i in exact})
            + find_invalid_boxes(images, tiny_px)
            + (find_empty_labels(images) if flag_empty else []))
