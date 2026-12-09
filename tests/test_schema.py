from pathlib import Path

from shared.schema import BBox, load_report


def test_bbox_roundtrip_and_iou():
    b = BBox.from_yolo(0.5, 0.5, 0.4, 0.2)
    assert b.to_yolo() == (0.5, 0.5, 0.4, 0.2) or all(
        abs(x - y) < 1e-9 for x, y in zip(b.to_yolo(), (0.5, 0.5, 0.4, 0.2))
    )
    assert abs(b.iou(b) - 1.0) < 1e-9
    far = BBox(x1=0.9, y1=0.9, x2=1.0, y2=1.0)
    assert b.iou(far) == 0.0
    assert b.is_valid()
    assert not BBox.from_yolo(0.4, 0.5, 1.2, 0.6).is_valid()


def test_mock_fixture_validates():
    r = load_report(Path("shared/sample_audit_report.json"))
    assert r.summary.total_issues == len(r.issues)
    assert r.summary.flagged_images == len({i.image_id for i in r.issues})
    ids = {im.image_id for im in r.images}
    assert all(i.image_id in ids for i in r.issues)
