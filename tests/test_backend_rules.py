"""Tests for the loader, rule checks, pipeline and safe ZIP extraction.
Each builds a tiny fake dataset in a temporary folder - no downloads needed."""
import zipfile
from pathlib import Path

import pytest
from PIL import Image, ImageEnhance

from backend.dataset import load_yolo_dataset
from backend.pipeline import run_audit
from backend.rules import run_rule_checks
from backend.upload import extract_zip_safely
from shared.schema import IssueType, Severity, Source


def make_dataset(root: Path, images: dict[str, list[str] | None], split: str = "train") -> Path:
    """images: name -> label lines (None = no label file)."""
    (root / "images" / split).mkdir(parents=True)
    (root / "labels" / split).mkdir(parents=True)
    (root / "data.yaml").write_text("names:\n  0: cat\n  1: dog\n")
    for i, (name, lines) in enumerate(images.items()):
        # different pictures: a gradient whose direction depends on i
        im = Image.new("RGB", (64, 48))
        im.putdata([((x * (i + 1) * 7) % 256, (y * (i + 3) * 5) % 256, ((x + y) * (i + 2)) % 256)
                    for y in range(48) for x in range(64)])
        im.save(root / "images" / split / f"{name}.jpg", quality=95)
        if lines is not None:
            (root / "labels" / split / f"{name}.txt").write_text("\n".join(lines) + "\n")
    return root


def types(issues):
    return [i.type for i in issues]


def test_loader_parses_valid_and_flags_bad_lines(tmp_path):
    root = make_dataset(tmp_path, {"a": ["0 0.5 0.5 0.2 0.2", "1 0.3 0.3 0.1 0.1"],
                                   "b": ["0 0.5 0.5", "x 0.5 0.5 0.2 0.2", "7 0.5 0.5 0.2 0.2"],
                                   "c": None})
    info, images, issues = load_yolo_dataset(root)
    assert info.class_names == ["cat", "dog"]
    assert info.num_images == 3 and info.num_annotations == 2
    assert info.class_distribution == {"cat": 1, "dog": 1}
    a = next(r for r in images if r.image_id.endswith("a.jpg"))
    assert a.width == 64 and a.height == 48 and a.annotations[0].class_name == "cat"
    assert types(issues) == [IssueType.INVALID_ANNOTATION] * 3          # three garbled lines in b
    assert all(i.source == Source.RULES for i in issues)


def test_loader_flags_corrupt_image(tmp_path):
    root = make_dataset(tmp_path, {"a": ["0 0.5 0.5 0.2 0.2"]})
    f = root / "images" / "train" / "a.jpg"
    f.write_bytes(f.read_bytes()[:200])
    _, images, issues = load_yolo_dataset(root)
    assert types(issues) == [IssueType.CORRUPT_IMAGE]
    assert images[0].width is None


def test_loader_flat_layout(tmp_path):
    (tmp_path / "images").mkdir()
    (tmp_path / "labels").mkdir()
    (tmp_path / "data.yaml").write_text("names: [cat]\n")
    Image.new("RGB", (10, 10)).save(tmp_path / "images" / "x.png")
    (tmp_path / "labels" / "x.txt").write_text("0 0.5 0.5 0.5 0.5\n")
    info, images, _ = load_yolo_dataset(tmp_path)
    assert images[0].image_id == "images/x.png" and len(images[0].annotations) == 1


def test_exact_and_near_duplicates(tmp_path):
    root = make_dataset(tmp_path, {"a": ["0 0.5 0.5 0.2 0.2"], "b": ["0 0.5 0.5 0.2 0.2"]})
    img = root / "images" / "train"
    (img / "a_copy.jpg").write_bytes((img / "a.jpg").read_bytes())
    with Image.open(img / "b.jpg") as im:
        ImageEnhance.Brightness(im).enhance(1.08).save(img / "b_resaved.jpg", quality=60)
    info, images, _ = load_yolo_dataset(root)
    issues = run_rule_checks(root, info, images)
    dup = [i for i in issues if i.type == IssueType.DUPLICATE_IMAGE]
    near = [i for i in issues if i.type == IssueType.NEAR_DUPLICATE_IMAGE]
    assert len(dup) == 1 and dup[0].image_id.endswith("a_copy.jpg") and dup[0].related_image_id.endswith("a.jpg")
    assert len(near) == 1 and {near[0].image_id[-14:], near[0].related_image_id[-5:]} == {"/b_resaved.jpg", "b.jpg"}


def test_invalid_boxes_and_tolerance(tmp_path):
    root = make_dataset(tmp_path, {"a": ["0 0.9 0.5 0.6 0.2",            # right edge at 1.2 -> high
                                         "0 0.5 0.5 0 0.2",              # zero width -> high
                                         "0 0.5 0.5 0.01 0.5",           # 0.64 px wide -> low (tiny)
                                         "0 0.7500005 0.5 0.5 0.2"]})    # overshoot 5e-7 -> ignored
    info, images, _ = load_yolo_dataset(root)
    issues = [i for i in run_rule_checks(root, info, images) if i.type == IssueType.INVALID_ANNOTATION]
    sev = sorted(i.severity.value for i in issues)
    assert sev == ["high", "high", "low"]
    assert any("right edge" in i.message for i in issues)


def test_empty_label(tmp_path):
    root = make_dataset(tmp_path, {"a": None, "b": [], "c": ["0 0.5 0.5 0.2 0.2"]})
    info, images, _ = load_yolo_dataset(root)
    empty = [i for i in run_rule_checks(root, info, images) if i.type == IssueType.EMPTY_LABEL]
    assert sorted(i.image_id[-5:] for i in empty) == ["a.jpg", "b.jpg"]
    assert all(i.severity == Severity.LOW for i in empty)


def test_pipeline_ids_summary(tmp_path):
    root = make_dataset(tmp_path, {"a": ["0 0.9 0.5 0.6 0.2"], "b": None, "c": ["1 0.5 0.5 0.2 0.2"]})
    r = run_audit(root, use_ai=False)
    assert r.model is None
    assert [i.issue_id for i in r.issues] == [f"ISS-{n:04d}" for n in range(1, len(r.issues) + 1)]
    assert r.issues[0].priority_score >= r.issues[-1].priority_score          # sorted by priority
    assert r.summary.total_images == 3 and r.summary.flagged_images == 2
    assert r.summary.quality_score == round(100 * (1 - 2 / 3), 1)


def test_zip_extraction_and_zip_slip(tmp_path):
    good = tmp_path / "good.zip"
    with zipfile.ZipFile(good, "w") as z:
        z.writestr("myset/data.yaml", "names: [cat]\n")
        z.writestr("myset/images/x.jpg", b"")
    root = extract_zip_safely(good, tmp_path / "out1")
    assert root.name == "myset" and (root / "data.yaml").exists()

    evil = tmp_path / "evil.zip"
    with zipfile.ZipFile(evil, "w") as z:
        z.writestr("../../escape.txt", "x")
    with pytest.raises(ValueError):
        extract_zip_safely(evil, tmp_path / "out2")
    assert not (tmp_path / "escape.txt").exists()


@pytest.mark.skipif(not Path("datasets/coco128/data.yaml").exists(), reason="run scripts/fetch_sample.py")
def test_pipeline_on_real_coco128():
    r = run_audit("datasets/coco128", use_ai=False)
    assert r.summary.total_images == 128
    assert r.summary.total_issues < 20     # a clean public dataset: only a handful of real rule findings
