"""YOLO dataset loading.

CONTRACT - do not change the signature without telling the team.
"""
from __future__ import annotations

import math
from collections import Counter
from pathlib import Path

import yaml
from PIL import Image, ImageFile

from shared.schema import (Annotation, BBox, DatasetInfo, ImageRecord, Issue, IssueType, Severity,
                           Source)

ImageFile.LOAD_TRUNCATED_IMAGES = False  # a cut-short file must fail to load, so we can flag it
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


def _class_names(root: Path) -> list[str]:
    for name in ("data.yaml", "dataset.yaml"):
        f = root / name
        if f.exists():
            data = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
            names = data.get("names", [])
            if isinstance(names, dict):
                return [str(names[k]) for k in sorted(names, key=int)]
            return [str(n) for n in names]
    raise FileNotFoundError(f"no data.yaml in {root}")


def _label_path(root: Path, img: Path) -> Path:
    """images/<split>/x.jpg -> labels/<split>/x.txt (also works for images/x.jpg)."""
    rel = img.relative_to(root / "images")
    return (root / "labels" / rel).with_suffix(".txt")


def _rule_issue(image_id: str, type_: IssueType, msg: str, line_no: int | None = None) -> Issue:
    return Issue(issue_id="", image_id=image_id, type=type_, source=Source.RULES,
                 severity=Severity.HIGH, priority_score=0.9,
                 message=msg if line_no is None else f"Line {line_no}: {msg}")


def load_yolo_dataset(root: str | Path) -> tuple[DatasetInfo, list[ImageRecord], list[Issue]]:
    """Parse a YOLO-format dataset.

    Supported layouts:
      root/images/<split>/*.jpg + root/labels/<split>/*.txt   (coco128 style)
      root/images/*.jpg          + root/labels/*.txt
    Class names come from root/data.yaml ('names' as list or dict).

    Never crashes on bad data: malformed label lines and undecodable images
    become Issue objects (INVALID_ANNOTATION / CORRUPT_IMAGE, source=rules)
    and the rest of the dataset still loads.

    Returns (dataset_info, image_records, load_time_issues). Issue ids are
    left as ""; backend.pipeline assigns final ISS-xxxx ids.
    """
    root = Path(root)
    if not (root / "images").is_dir():
        raise FileNotFoundError(f"{root} has no images/ folder")
    names = _class_names(root)
    images: list[ImageRecord] = []
    issues: list[Issue] = []
    counts: Counter[str] = Counter()

    for img_path in sorted(p for p in (root / "images").rglob("*") if p.suffix.lower() in IMAGE_EXTS):
        image_id = img_path.relative_to(root).as_posix()
        rec = ImageRecord(image_id=image_id, path=image_id)

        # 1. can the picture be opened?
        try:
            with Image.open(img_path) as im:
                im.verify()
            with Image.open(img_path) as im:
                im.load()
                rec.width, rec.height = im.size
        except Exception as e:  # any decoding failure counts
            issues.append(_rule_issue(image_id, IssueType.CORRUPT_IMAGE,
                                      f"Image file cannot be opened ({type(e).__name__})."))

        # 2. parse its label file (missing file = no annotations, not an error)
        lbl = _label_path(root, img_path)
        if lbl.exists():
            for n, raw in enumerate(lbl.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                line = raw.strip()
                if not line:
                    continue
                parts = line.split()
                if len(parts) != 5:
                    issues.append(_rule_issue(image_id, IssueType.INVALID_ANNOTATION,
                                              f"expected 5 values, found {len(parts)}.", n))
                    continue
                try:
                    cid_f = float(parts[0])
                    cx, cy, w, h = (float(x) for x in parts[1:])
                except ValueError:
                    issues.append(_rule_issue(image_id, IssueType.INVALID_ANNOTATION,
                                              "contains a non-numeric value.", n))
                    continue
                # float() accepts "nan"/"inf"; NaN fails every comparison, so later checks would miss it
                if not all(math.isfinite(v) for v in (cid_f, cx, cy, w, h)):
                    issues.append(_rule_issue(image_id, IssueType.INVALID_ANNOTATION,
                                              "contains nan or inf.", n))
                    continue
                if not cid_f.is_integer():
                    issues.append(_rule_issue(image_id, IssueType.INVALID_ANNOTATION,
                                              f"class id {parts[0]} is not a whole number.", n))
                    continue
                cid = int(cid_f)
                if not 0 <= cid < len(names):
                    issues.append(_rule_issue(image_id, IssueType.INVALID_ANNOTATION,
                                              f"class id {cid} is not in data.yaml (0-{len(names) - 1}).", n))
                    continue
                rec.annotations.append(Annotation(class_id=cid, class_name=names[cid],
                                                  bbox=BBox.from_yolo(cx, cy, w, h), line_no=n))
                counts[names[cid]] += 1
        images.append(rec)

    info = DatasetInfo(name=root.name, root=root.as_posix(), class_names=names,
                       num_images=len(images), num_annotations=sum(counts.values()),
                       class_distribution=dict(counts.most_common()))
    return info, images, issues
